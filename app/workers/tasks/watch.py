"""
Watch worker — runs every 5 minutes per portal via Celery beat.
Detects new job postings, deduplicates via Redis hash set,
stores in job_postings table, triggers match task for each new posting.
"""
import hashlib
import json
from celery import shared_task
from celery.utils.log import get_task_logger
from app.workers.celery_app import celery_app
from app.workers.db import get_sync_db
from app.core.config import settings

logger = get_task_logger(__name__)


def _make_dedup_hash(source: str, external_job_id: str) -> str:
    """SHA256 of source + external_job_id — stored in Redis with 24h TTL."""
    raw = f"{source}:{external_job_id}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _is_duplicate(redis_client, dedup_hash: str) -> bool:
    """Returns True if this job was already processed within the last 24 hours."""
    key = f"jd:seen:{dedup_hash}"
    exists = redis_client.exists(key)
    if not exists:
        redis_client.setex(key, settings.redis_dedup_ttl, "1")
    return bool(exists)


# ── Naukri scraper ────────────────────────────────────────────────────────

def _scrape_naukri(limit: int = 50) -> list[dict]:
    """
    Scrape new job postings from Naukri using Playwright.
    Returns list of normalised job dicts.

    In production: uses Oxylabs India residential proxy.
    In development: uses local browser, no proxy (set ENVIRONMENT=development).

    TODO: implement full Playwright flow:
    1. Navigate to naukri.com with session cookies
    2. Search by configured keywords (BFSI, Risk, Compliance, etc.)
    3. Filter: posted today / last 24h
    4. Extract job cards: title, company, location, salary, JD link
    5. For each job card: navigate to JD page, extract full text
    6. Handle pagination up to `limit` results
    """
    logger.info("naukri_scrape_start", limit=limit)

    # ── STUB — replace with full Playwright implementation ────────────
    # This stub returns an empty list so the pipeline can be tested
    # end-to-end before the scraper is wired.
    jobs = []
    logger.info("naukri_scrape_complete", found=len(jobs))
    return jobs


# ── LinkedIn scraper ──────────────────────────────────────────────────────

def _scrape_linkedin(limit: int = 50) -> list[dict]:
    """
    Scrape new job postings from LinkedIn using Playwright + candidate OAuth session.
    Targets LinkedIn Easy Apply roles in India.

    TODO: implement full Playwright flow:
    1. Load candidate's LinkedIn session (encrypted cookie from DB)
    2. Navigate to Jobs search with filters: India, Easy Apply, last 24h
    3. Extract job listings: title, company, location, job_id, apply_url
    4. For each listing: extract full JD text
    5. Detect if Easy Apply available — skip if redirect-only apply
    """
    logger.info("linkedin_scrape_start", limit=limit)

    # ── STUB ──────────────────────────────────────────────────────────
    jobs = []
    logger.info("linkedin_scrape_complete", found=len(jobs))
    return jobs


# ── Normalise raw scrape output ───────────────────────────────────────────

def _normalise_job(raw: dict, source: str) -> dict:
    """
    Normalise raw scraped job dict into the job_postings schema.
    All fields optional except title, company, apply_url, external_job_id.
    """
    return {
        "source": source,
        "external_job_id": str(raw.get("job_id", "")),
        "apply_url": raw.get("apply_url", ""),
        "portal_apply_type": raw.get("apply_type", "form"),
        "title": raw.get("title", ""),
        "company_name": raw.get("company", ""),
        "company_domain": raw.get("company_domain"),
        "location_city": raw.get("city"),
        "location_state": raw.get("state"),
        "work_mode": raw.get("work_mode"),
        "salary_min_lpa": raw.get("salary_min"),
        "salary_max_lpa": raw.get("salary_max"),
        "salary_display": raw.get("salary_display"),
        "experience_min_years": raw.get("exp_min"),
        "experience_max_years": raw.get("exp_max"),
        "required_skills": raw.get("skills", []),
        "industries": raw.get("industries", []),
        "jd_text": raw.get("jd_text", ""),
        "open_text_questions": raw.get("questions", []),
        "posted_at": raw.get("posted_at"),
    }


# ── Store new posting + trigger match ────────────────────────────────────

def _store_and_queue(normalised: dict, dedup_hash: str) -> str | None:
    """
    Stores job posting in DB. Returns job_id if new, None if duplicate in DB.
    Triggers embed_and_match task after successful insert.
    """
    from app.models.job import JobPosting
    from sqlalchemy.exc import IntegrityError

    with get_sync_db() as db:
        job = JobPosting(
            **{k: v for k, v in normalised.items() if v is not None},
            dedup_hash=dedup_hash,
        )
        try:
            db.add(job)
            db.commit()
            db.refresh(job)
            job_id = str(job.id)
            logger.info(
                "job_posting_stored",
                job_id=job_id,
                title=job.title,
                company=job.company_name,
                source=job.source,
            )
            return job_id
        except IntegrityError:
            # Unique constraint on (source, external_job_id) — already exists
            db.rollback()
            return None


# ── Main watch task ───────────────────────────────────────────────────────

@celery_app.task(
    name="app.workers.tasks.watch.watch_portal",
    bind=True,
    max_retries=3,
    default_retry_delay=120,
    queue="watch_queue",
)
def watch_portal(self, portal: str):
    """
    Entry point called by Celery beat every 5 minutes per portal.
    Scrapes new postings, deduplicates, stores, queues matching.

    Args:
        portal: "naukri" | "linkedin" | "iimjobs" | "foundit"
    """
    import redis as redis_lib

    logger.info("watch_portal_start", portal=portal)

    try:
        r = redis_lib.from_url(settings.redis_url, decode_responses=True)

        # Scrape — delegate to portal-specific scrapers
        if portal == "naukri":
            from app.workers.scrapers.naukri import watch_naukri
            raw_jobs = watch_naukri()
        elif portal == "linkedin":
            from app.workers.scrapers.linkedin import watch_linkedin
            raw_jobs = watch_linkedin()
        else:
            logger.warning("watch_portal_unknown", portal=portal)
            return {"portal": portal, "status": "unknown_portal"}

        new_count = 0
        duplicate_count = 0

        for raw in raw_jobs:
            source = portal
            external_id = str(raw.get("job_id", ""))
            if not external_id:
                continue

            dedup_hash = _make_dedup_hash(source, external_id)

            # Redis dedup check — skip if seen in last 24h
            if _is_duplicate(r, dedup_hash):
                duplicate_count += 1
                continue

            normalised = _normalise_job(raw, source)
            if not normalised["title"] or not normalised["company_name"]:
                continue

            job_id = _store_and_queue(normalised, dedup_hash)
            if job_id:
                new_count += 1
                # Trigger embed + match for this new posting
                from app.workers.tasks.match import embed_and_match
                embed_and_match.apply_async(
                    args=[job_id],
                    queue="match_queue",
                    priority=5,
                )

        logger.info(
            "watch_portal_complete",
            portal=portal,
            new=new_count,
            duplicates=duplicate_count,
        )
        return {"portal": portal, "new": new_count, "duplicates": duplicate_count}

    except Exception as exc:
        logger.error("watch_portal_error", portal=portal, error=str(exc))
        raise self.retry(exc=exc)
