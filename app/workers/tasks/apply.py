"""
Apply worker — uses Playwright to submit job applications to portals.
One concurrent Playwright session per candidate (enforced via Redis set).
Captures full receipt: fields submitted, confirmation ID, timestamp.
Sends WhatsApp receipt notification on completion.
"""
import json
from celery.utils.log import get_task_logger
from app.workers.celery_app import celery_app
from app.workers.db import get_sync_db
from app.core.config import settings

logger = get_task_logger(__name__)

# ── Session guard ─────────────────────────────────────────────────────────

def _acquire_session(redis_client, candidate_id: str, application_id: str) -> bool:
    """
    Add application_id to candidate's active session set.
    Returns False if candidate already has max concurrent sessions.
    """
    key = f"active_sessions:{candidate_id}"
    current = redis_client.scard(key)
    if current >= settings.rate_limit_concurrent_sessions:
        return False
    redis_client.sadd(key, application_id)
    redis_client.expire(key, 3600)     # safety expiry — cleared on completion
    return True


def _release_session(redis_client, candidate_id: str, application_id: str):
    """Remove application from active session set on completion or failure."""
    key = f"active_sessions:{candidate_id}"
    redis_client.srem(key, application_id)


# ── Portal apply handlers ─────────────────────────────────────────────────

def _apply_naukri(page, candidate_data: dict, job_data: dict) -> dict:
    """
    Playwright handler for Naukri Quick Apply.
    Returns receipt dict with fields submitted and confirmation.

    Flow:
    1. Navigate to apply_url
    2. Detect Quick Apply button — click
    3. Fill any additional fields (notice period, current salary, etc.)
    4. Upload tailored resume PDF
    5. Submit and capture confirmation
    """
    # TODO: implement full Playwright flow
    logger.info("naukri_apply_stub", job_id=job_data.get("id"))
    return {
        "portal": "naukri",
        "status": "stub",
        "fields_submitted": {},
        "confirmation_id": None,
    }


def _apply_linkedin(page, candidate_data: dict, job_data: dict) -> dict:
    """
    Playwright handler for LinkedIn Easy Apply.
    Multi-step form: contact info → resume → screening questions → submit.

    Flow:
    1. Navigate to LinkedIn job URL with candidate's OAuth session
    2. Click Easy Apply button
    3. Step through each modal:
       - Contact info: pre-filled from profile
       - Resume: upload tailored PDF
       - Screening questions: answer using open_text_answers
       - Work authorisation: "Yes, I am authorised to work in India"
    4. Submit and capture confirmation message
    """
    # TODO: implement full Playwright flow
    logger.info("linkedin_apply_stub", job_id=job_data.get("id"))
    return {
        "portal": "linkedin",
        "status": "stub",
        "fields_submitted": {},
        "confirmation_id": None,
    }


def _get_apply_handler(portal: str):
    handlers = {
        "naukri": _apply_naukri,
        "linkedin": _apply_linkedin,
    }
    return handlers.get(portal)


# ── Main apply task ───────────────────────────────────────────────────────

@celery_app.task(
    name="app.workers.tasks.apply.submit_application",
    bind=True,
    max_retries=3,
    default_retry_delay=300,    # 5 min between retries — portal may be rate limiting
    queue="apply_queue",
    time_limit=300,             # 5 minutes max per application
    priority=9,
)
def submit_application(self, application_id: str):
    """
    Submit a single job application via Playwright.

    Guards:
    - Candidate not paused
    - Concurrent session limit (Redis set)
    - Retry up to 3 times on portal errors
    - Dead-letter on max retries — mark FAILED, send WhatsApp error notice

    On success:
    - Creates ApplicationReceipt
    - Updates Application status → APPLIED
    - Sends WhatsApp receipt notification
    - Increments monthly usage counter
    """
    import redis as redis_lib
    from sqlalchemy import select, update
    from datetime import datetime, timezone
    from uuid import UUID
    from app.models.application import Application, ApplicationStatus, ApplicationReceipt
    from app.models.job import JobPosting
    from app.models.candidate import Candidate, CandidateProfile

    logger.info("apply_start", application_id=application_id)

    r = redis_lib.from_url(settings.redis_url, decode_responses=True)

    with get_sync_db() as db:
        # Load application
        app_result = db.execute(
            select(Application).where(Application.id == UUID(application_id))
        ).scalar_one_or_none()

        if not app_result:
            logger.error("apply_no_application", application_id=application_id)
            return {"status": "error", "reason": "not_found"}

        candidate_id = str(app_result.candidate_id)
        job_id = str(app_result.job_id)

        # Check candidate is not paused
        candidate = db.execute(
            select(Candidate).where(Candidate.id == app_result.candidate_id)
        ).scalar_one_or_none()

        if not candidate or candidate.is_paused:
            logger.info("apply_candidate_paused", candidate_id=candidate_id)
            db.execute(
                update(Application)
                .where(Application.id == UUID(application_id))
                .values(status=ApplicationStatus.QUEUED)  # requeue — not failed
            )
            db.commit()
            return {"status": "requeued", "reason": "candidate_paused"}

        # Acquire concurrent session slot
        if not _acquire_session(r, candidate_id, application_id):
            logger.warning("apply_session_limit", candidate_id=candidate_id)
            raise self.retry(countdown=120, exc=Exception("Concurrent session limit"))

        # Load job
        job = db.execute(
            select(JobPosting).where(JobPosting.id == UUID(job_id))
        ).scalar_one_or_none()

        profile = db.execute(
            select(CandidateProfile).where(
                CandidateProfile.candidate_id == app_result.candidate_id
            )
        ).scalar_one_or_none()

        if not job or not profile:
            _release_session(r, candidate_id, application_id)
            return {"status": "error", "reason": "missing_data"}

        # Update: mark apply started
        db.execute(
            update(Application)
            .where(Application.id == UUID(application_id))
            .values(
                apply_started_at=datetime.now(timezone.utc),
                apply_worker_id=self.request.id,
            )
        )
        db.commit()

    try:
        # ── Playwright apply ──────────────────────────────────────────
        from app.workers.scrapers.naukri import apply_naukri
        from app.workers.scrapers.linkedin import apply_linkedin
        portal_handlers = {
            "naukri": apply_naukri,
            "linkedin": apply_linkedin,
        }
        handler = portal_handlers.get(job.source)
        if not handler:
            logger.warning("apply_no_handler", source=job.source)
            _release_session(r, candidate_id, application_id)
            return {"status": "skipped", "reason": f"no_handler_for_{job.source}"}

        # Build data dicts for handler
        candidate_data = {
            "id": candidate_id,
            "name": f"{candidate.first_name} {candidate.last_name}",
            "city": candidate.city,
            "cover_letter": app_result.cover_letter_text,
            "open_text_answers": app_result.open_text_answers or [],
            "tailored_resume_s3_key": app_result.tailored_resume_s3_key,
            "notice_period_days": profile.notice_period_days,
            "current_salary_lpa": profile.current_salary_lpa,
            "expected_salary_min_lpa": profile.expected_salary_min_lpa,
        }

        job_data = {
            "id": job_id,
            "title": job.title,
            "company": job.company_name,
            "apply_url": job.apply_url,
            "portal_apply_type": job.portal_apply_type,
            "open_text_questions": job.open_text_questions or [],
        }

        # Launch Playwright
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            # Use chromium — headless in production, headed in dev for debugging
            headless = settings.environment != "development"
            browser = pw.chromium.launch(
                headless=headless,
                args=[
                    "--no-sandbox",
                    "--disable-blink-features=AutomationControlled",
                ],
            )
            context = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1280, "height": 800},
                locale="en-IN",
                timezone_id="Asia/Kolkata",
            )
            page = context.new_page()

            try:
                receipt_data = handler(page, candidate_data, job_data)
            finally:
                browser.close()

        # ── Store receipt + update application ────────────────────────
        with get_sync_db() as db:
            now = datetime.now(timezone.utc)

            receipt = ApplicationReceipt(
                application_id=UUID(application_id),
                fields_submitted=receipt_data.get("fields_submitted", {}),
                files_attached=[{"name": "resume.pdf", "s3_key": app_result.tailored_resume_s3_key}]
                    if app_result.tailored_resume_s3_key else [],
                portal_response_raw=receipt_data.get("portal_response"),
            )
            db.add(receipt)

            db.execute(
                update(Application)
                .where(Application.id == UUID(application_id))
                .values(
                    status=ApplicationStatus.APPLIED,
                    apply_completed_at=now,
                    portal_confirmation_id=receipt_data.get("confirmation_id"),
                    retry_count=self.request.retries,
                )
            )
            db.commit()

        # Increment monthly usage
        from app.services.billing_service import increment_application_usage
        from app.workers.db import get_sync_db as gsd
        import asyncio

        with get_sync_db() as db2:
            from sqlalchemy import update as sa_update
            from app.models.billing import Subscription
            db2.execute(
                sa_update(Subscription)
                .where(Subscription.candidate_id == UUID(candidate_id))
                .values(
                    applications_used_this_month=Subscription.applications_used_this_month + 1
                )
            )
            db2.commit()

        # Send WhatsApp receipt
        from app.workers.tasks.notify import send_application_receipt
        send_application_receipt.apply_async(
            args=[application_id],
            queue="match_queue",
            priority=8,
        )

        logger.info(
            "apply_complete",
            application_id=application_id,
            candidate_id=candidate_id,
            portal=job.source,
            company=job.company_name,
        )
        return {"status": "applied", "application_id": application_id}

    except Exception as exc:
        logger.error("apply_error", application_id=application_id, error=str(exc))

        # Update retry count
        with get_sync_db() as db:
            retry_num = self.request.retries + 1
            new_status = (
                ApplicationStatus.FAILED
                if retry_num >= self.max_retries
                else ApplicationStatus.QUEUED
            )
            db.execute(
                update(Application)
                .where(Application.id == UUID(application_id))
                .values(
                    status=new_status,
                    retry_count=retry_num,
                    error_detail=str(exc)[:500],
                )
            )
            db.commit()

        raise self.retry(exc=exc)

    finally:
        _release_session(r, candidate_id, application_id)
