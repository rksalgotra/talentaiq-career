"""
Match worker — triggered by watch task for each new job posting.
1. Embeds JD text → 1536-dim vector
2. ANN search via pgvector against all active candidate resume vectors
3. Applies hard filters (location, salary, blacklist, experience)
4. Creates match_score records for qualifying candidates
5. Triggers WhatsApp alert for high-score matches
"""
import structlog
from app.workers.celery_app import celery_app
from app.workers.db import get_sync_db
from app.core.config import settings

logger = structlog.get_logger()


def _embed_text(text: str) -> list[float]:
    """
    Generate 384-dim embedding using the same local sentence-transformers
    model (all-MiniLM-L6-v2) used for resume embeddings, so job and
    candidate vectors live in the same semantic space and are directly
    comparable via cosine similarity.
    """
    from app.services.resume_service import generate_embedding
    return generate_embedding(text)


def _extract_jd_keywords(jd_text: str) -> list[str]:
    """
    Use Haiku to extract key skills and requirements from JD.
    Stored in job_postings.jd_keywords for hard-filter matching.
    """
    import anthropic
    import json

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

    response = client.messages.create(
        model=settings.haiku_model,
        max_tokens=300,
        system=(
            "Extract skills, tools, certifications, and domain keywords from this job description. "
            "Return ONLY a JSON array of strings (max 30 items). No preamble, no markdown."
        ),
        messages=[{"role": "user", "content": jd_text[:3000]}],
    )

    raw = response.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    try:
        return json.loads(raw)
    except Exception as e:
        logger.warning("jd_keyword_extraction_failed", error=str(e), raw_response=raw[:200])
        return []


def _hard_filter_passes(candidate_prefs, job, candidate_profile=None) -> tuple[bool, dict]:
    """
    Apply hard filters before running expensive vector similarity.
    Returns (passes, breakdown) where breakdown explains each filter result.
    """
    breakdown = {}

    # Title quality filter — catches low-quality postings (mass walk-in
    # drives, BPO, bare generic titles) regardless of when the job was
    # scraped, so fixes to naukri.py's title filter apply retroactively
    # to jobs already stored, not just newly scraped ones.
    if job.source == "naukri":
        from app.workers.scrapers.naukri import _is_low_quality_title
        if _is_low_quality_title(job.title or ""):
            breakdown["title_quality"] = False
            return False, breakdown
    breakdown["title_quality"] = True


    # Location filter
    if candidate_prefs.preferred_cities and job.location_city:
        city_match = any(
            c.lower() in job.location_city.lower()
            for c in candidate_prefs.preferred_cities
        )
        if not city_match and not candidate_prefs.open_to_relocation:
            breakdown["location"] = False
            return False, breakdown
    breakdown["location"] = True

    # Experience filter — reject postings well above the candidate's level.
    # Naukri's experience_min_years is often absent (freelance/consultancy
    # postings), so this only fires when both values are actually known.
    # A 1-year buffer avoids rejecting borderline "0-2 yrs" style postings.
    if (
        candidate_profile
        and candidate_profile.total_experience_years is not None
        and job.experience_min_years is not None
    ):
        if job.experience_min_years > candidate_profile.total_experience_years + 1:
            breakdown["experience"] = False
            return False, breakdown
    breakdown["experience"] = True

    # Salary-ceiling fallback — when experience_min_years is missing
    # (common in scraped data), a job's salary band is still a strong
    # signal of seniority. Reject postings whose salary floor implies
    # a much more senior hire than this candidate's own profile.
    if (
        candidate_profile
        and candidate_profile.total_experience_years is not None
        and candidate_profile.total_experience_years <= 2
        and job.salary_min_lpa is not None
        and job.salary_min_lpa > 9
    ):
        breakdown["salary_seniority"] = False
        return False, breakdown
    breakdown["salary_seniority"] = True


    # Salary filter
    if candidate_prefs.min_salary_lpa and job.salary_max_lpa:
        if job.salary_max_lpa < candidate_prefs.min_salary_lpa:
            breakdown["salary"] = False
            return False, breakdown
    breakdown["salary"] = True

    # Blacklist filter
    if candidate_prefs.blacklisted_companies and job.company_name:
        blacklisted = any(
            b.lower() in job.company_name.lower()
            for b in candidate_prefs.blacklisted_companies
        )
        if blacklisted:
            breakdown["blacklist"] = False
            return False, breakdown
    breakdown["blacklist"] = True

    # Work mode filter
    if candidate_prefs.work_modes and job.work_mode:
        if job.work_mode not in candidate_prefs.work_modes:
            breakdown["work_mode"] = False
            return False, breakdown
    breakdown["work_mode"] = True

    return True, breakdown


def _compute_final_score(
    vector_score: float,
    breakdown: dict,
    candidate_profile,
    job,
) -> float:
    """
    Adjust raw vector similarity score with hard-filter bonuses.
    Final score is what the candidate sees and what drives alert threshold.
    """
    score = vector_score

    # Premier institute bonus
    if candidate_profile.has_premier_institute:
        score = min(1.0, score + 0.02)

    # Skills overlap bonus
    if candidate_profile.skills and job.jd_keywords:
        candidate_skills = {s.lower() for s in candidate_profile.skills}
        jd_skills = {k.lower() for k in job.jd_keywords}
        overlap = len(candidate_skills & jd_skills)
        score = min(1.0, score + (overlap * 0.01))

    return round(score, 4)


# ── Main match task ───────────────────────────────────────────────────────

@celery_app.task(
    name="app.workers.tasks.match.embed_and_match",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    queue="match_queue",
)
def embed_and_match(self, job_id: str):
    """
    For a new job posting:
    1. Generate JD embedding + extract keywords
    2. ANN search against all active candidate resume vectors
    3. Apply hard filters per candidate preferences
    4. Create match_score records for candidates above threshold
    5. Queue WhatsApp alerts for high-scoring matches
    """
    from sqlalchemy import select, update
    from sqlalchemy.exc import IntegrityError
    from app.models.job import JobPosting
    from app.models.candidate import Candidate, CandidateProfile, CandidatePreferences
    from app.models.match import MatchScore
    from uuid import UUID

    logger.info("embed_and_match_start", job_id=job_id)

    try:
        with get_sync_db() as db:
            # Load job posting
            job = db.execute(
                select(JobPosting).where(JobPosting.id == UUID(job_id))
            ).scalar_one_or_none()

            if not job or not job.jd_text:
                logger.warning("embed_and_match_no_job", job_id=job_id)
                return {"status": "skipped", "reason": "no_jd_text"}

            # Step 1: Embed JD + extract keywords
            jd_vector = _embed_text(job.jd_text)
            jd_keywords = _extract_jd_keywords(job.jd_text)

            # Update job with vector + keywords
            db.execute(
                update(JobPosting)
                .where(JobPosting.id == UUID(job_id))
                .values(
                    jd_vector=jd_vector,
                    jd_keywords=jd_keywords,
                )
            )
            db.commit()

            # Step 2: ANN search — find top-N candidates by resume vector similarity
            # pgvector cosine distance operator: <=>
            # Returns candidates sorted by similarity (closest first)
            from sqlalchemy import text as sa_text

            ann_results = db.execute(sa_text("""
                SELECT
                    cp.candidate_id,
                    1 - (cp.resume_vector <=> CAST(:jd_vector AS vector)) AS cosine_similarity
                FROM candidate_profiles cp
                JOIN candidates c ON c.id = cp.candidate_id
                WHERE
                    cp.resume_vector IS NOT NULL
                    AND c.is_active = true
                    AND c.is_paused = false
                    AND c.data_deletion_requested_at IS NULL
                ORDER BY cp.resume_vector <=> CAST(:jd_vector AS vector)
                LIMIT 200
            """), {"jd_vector": str(jd_vector)}).fetchall()

            if not ann_results:
                logger.info("embed_and_match_no_candidates", job_id=job_id)
                return {"status": "no_candidates"}

            # Step 3: Hard filter + score each candidate
            match_count = 0
            alert_count = 0

            for row in ann_results:
                candidate_id = row.candidate_id
                vector_score = float(row.cosine_similarity)

                # Skip below minimum viable similarity
                if vector_score < 0.50:
                    continue

                # Load preferences and profile
                prefs = db.execute(
                    select(CandidatePreferences).where(
                        CandidatePreferences.candidate_id == candidate_id
                    )
                ).scalar_one_or_none()

                profile = db.execute(
                    select(CandidateProfile).where(
                        CandidateProfile.candidate_id == candidate_id
                    )
                ).scalar_one_or_none()

                if not prefs or not profile:
                    continue

                # Hard filters
                passes, filter_breakdown = _hard_filter_passes(prefs, job, profile)
                if not passes:
                    continue

                # Final score
                final_score = _compute_final_score(
                    vector_score, filter_breakdown, profile, job
                )

                alert_threshold = prefs.min_match_score_to_alert or settings.match_score_threshold
                should_alert = final_score >= alert_threshold

                # Create match score record
                match = MatchScore(
                    candidate_id=candidate_id,
                    job_id=UUID(job_id),
                    vector_score=vector_score,
                    final_score=final_score,
                    score_breakdown={
                        **filter_breakdown,
                        "vector": round(vector_score, 4),
                        "final": final_score,
                    },
                    alert_sent=False,
                )
                try:
                    db.add(match)
                    db.commit()
                    db.refresh(match)
                    match_count += 1

                    # Queue alert if above threshold
                    if should_alert:
                        from app.workers.tasks.notify import send_match_alert
                        send_match_alert.apply_async(
                            args=[str(match.id)],
                            queue="match_queue",
                            priority=8,
                        )
                        alert_count += 1

                    # Auto-apply if candidate has auto mode enabled
                    auto_threshold = prefs.min_match_score_to_auto_apply or 0.85
                    if (
                        prefs.auto_apply_enabled
                        and prefs.apply_mode == "auto"
                        and final_score >= auto_threshold
                    ):
                        from app.workers.tasks.tailor import tailor_and_apply
                        tailor_and_apply.apply_async(
                            args=[str(candidate_id), job_id],
                            queue="tailor_queue",
                            priority=6,
                        )

                except IntegrityError:
                    db.rollback()
                    continue

            logger.info(
                "embed_and_match_complete",
                job_id=job_id,
                candidates_evaluated=len(ann_results),
                matches_created=match_count,
                alerts_queued=alert_count,
            )

            return {
                "job_id": job_id,
                "evaluated": len(ann_results),
                "matches": match_count,
                "alerts": alert_count,
            }

    except Exception as exc:
        logger.error("embed_and_match_error", job_id=job_id, error=str(exc))
        raise self.retry(exc=exc)
