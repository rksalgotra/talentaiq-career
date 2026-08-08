"""
Notify worker — sends WhatsApp messages via Meta WABA.
Two message types:
  1. Match alert  — new job match, Apply/Skip quick-reply buttons
  2. Apply receipt — confirmation after successful submission
"""
import httpx
import structlog
from app.workers.celery_app import celery_app
from app.workers.db import get_sync_db
from app.core.config import settings

logger = structlog.get_logger()

WABA_API_URL = (
    f"https://graph.facebook.com/{settings.waba_api_version}"
    f"/{settings.waba_phone_number_id}/messages"
)

WABA_HEADERS = {
    "Content-Type": "application/json",
    # Authorization header added at send time from settings
}


def _send_waba_message(payload: dict) -> bool:
    """
    Send a single WhatsApp message via Meta Graph API.
    Returns True on success, False on failure.
    """
    try:
        response = httpx.post(
            WABA_API_URL,
            json=payload,
            headers={
                **WABA_HEADERS,
                "Authorization": f"Bearer {settings.waba_app_secret}",
            },
            timeout=10.0,
        )
        if response.status_code == 200:
            return True
        logger.error(
            "waba_send_failed",
            status=response.status_code,
            body=response.text[:200],
        )
        return False
    except Exception as e:
        logger.error("waba_send_error", error=str(e))
        return False


def _build_match_alert_payload(
    wa_phone: str,
    match_id: str,
    job_title: str,
    company: str,
    score_pct: int,
    city: str,
    salary_display: str,
) -> dict:
    """
    Interactive message with Apply / Skip / Details buttons.
    Uses Meta's interactive button message format.
    Free within 24-hour service window; marketing rate otherwise.
    """
    body_text = (
        f"🎯 *New match: {score_pct}%*\n\n"
        f"*{job_title}*\n"
        f"{company} · {city or 'India'}\n"
        f"{salary_display or 'Salary not disclosed'}\n\n"
        f"Want me to apply for you?"
    )

    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": wa_phone,
        "type": "interactive",
        "interactive": {
            "type": "button",
            "body": {"text": body_text},
            "action": {
                "buttons": [
                    {
                        "type": "reply",
                        "reply": {"id": f"apply:{match_id}", "title": "✅ Apply"},
                    },
                    {
                        "type": "reply",
                        "reply": {"id": f"skip:{match_id}", "title": "❌ Skip"},
                    },
                    {
                        "type": "reply",
                        "reply": {"id": f"details:{match_id}", "title": "ℹ️ Details"},
                    },
                ]
            },
        },
    }


def _build_receipt_payload(
    wa_phone: str,
    job_title: str,
    company: str,
    application_id: str,
) -> dict:
    """Utility message (₹0.115) — application confirmation receipt."""
    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": wa_phone,
        "type": "text",
        "text": {
            "body": (
                f"✅ *Application submitted!*\n\n"
                f"*{job_title}* at {company}\n\n"
                f"I'll notify you the moment a recruiter replies. "
                f"Track all applications at career.talentaiq.in/tracker\n\n"
                f"Ref: `{application_id[:8]}`"
            )
        },
    }


# ── Send pending alerts task ──────────────────────────────────────────────

@celery_app.task(
    name="app.workers.tasks.notify.send_pending_alerts",
    queue="match_queue",
    max_retries=2,
)
def send_pending_alerts():
    """
    Runs every 2 minutes via beat.
    Finds match_score records where alert_sent=False and final_score >= threshold.
    Sends WhatsApp alert for each. Batches up to 50 per run.
    """
    from sqlalchemy import select, update
    from datetime import datetime, timezone
    from app.models.match import MatchScore
    from app.models.job import JobPosting
    from app.models.candidate import Candidate
    from app.models.session import WhatsAppSession

    with get_sync_db() as db:
        # Find pending alerts
        pending = db.execute(
            select(MatchScore, JobPosting, Candidate)
            .join(JobPosting, MatchScore.job_id == JobPosting.id)
            .join(Candidate, MatchScore.candidate_id == Candidate.id)
            .where(
                MatchScore.alert_sent == False,
                MatchScore.final_score >= settings.match_score_threshold,
                MatchScore.candidate_action.is_(None),
                JobPosting.is_active == True,
                Candidate.is_active == True,
                Candidate.is_paused == False,
            )
            .limit(50)
        ).all()

        sent_count = 0
        for match, job, candidate in pending:
            # Get candidate's WhatsApp number from session table
            wa_session = db.execute(
                select(WhatsAppSession).where(
                    WhatsAppSession.candidate_id == candidate.id
                )
            ).scalar_one_or_none()

            if not wa_session or not wa_session.wa_phone_number:
                logger.debug("no_wa_number", candidate_id=str(candidate.id))
                # Mark as sent to avoid re-processing; candidate has no WA
                db.execute(
                    update(MatchScore)
                    .where(MatchScore.id == match.id)
                    .values(alert_sent=True, alerted_at=datetime.now(timezone.utc))
                )
                continue

            score_pct = int(match.final_score * 100)
            payload = _build_match_alert_payload(
                wa_phone=wa_session.wa_phone_number,
                match_id=str(match.id),
                job_title=job.title,
                company=job.company_name,
                score_pct=score_pct,
                city=job.location_city,
                salary_display=job.salary_display,
            )

            success = _send_waba_message(payload)
            now = datetime.now(timezone.utc)

            db.execute(
                update(MatchScore)
                .where(MatchScore.id == match.id)
                .values(alert_sent=True, alerted_at=now)
            )

            if success:
                sent_count += 1
                logger.info(
                    "match_alert_sent",
                    match_id=str(match.id),
                    candidate_id=str(candidate.id),
                    score=score_pct,
                )

        db.commit()

    logger.info("send_pending_alerts_complete", sent=sent_count, total=len(pending))
    return {"sent": sent_count, "total": len(pending)}


# ── Send single match alert ───────────────────────────────────────────────

@celery_app.task(
    name="app.workers.tasks.notify.send_match_alert",
    queue="match_queue",
    priority=8,
    max_retries=2,
)
def send_match_alert(match_id: str):
    """Send WhatsApp alert for a specific match_id. Called directly by match task."""
    from sqlalchemy import select, update
    from datetime import datetime, timezone
    from uuid import UUID
    from app.models.match import MatchScore
    from app.models.job import JobPosting
    from app.models.candidate import Candidate
    from app.models.session import WhatsAppSession

    with get_sync_db() as db:
        match = db.execute(
            select(MatchScore).where(MatchScore.id == UUID(match_id))
        ).scalar_one_or_none()

        if not match or match.alert_sent:
            return {"status": "skipped"}

        job = db.execute(
            select(JobPosting).where(JobPosting.id == match.job_id)
        ).scalar_one_or_none()

        candidate = db.execute(
            select(Candidate).where(Candidate.id == match.candidate_id)
        ).scalar_one_or_none()

        wa_session = db.execute(
            select(WhatsAppSession).where(
                WhatsAppSession.candidate_id == match.candidate_id
            )
        ).scalar_one_or_none()

        if not wa_session or not wa_session.wa_phone_number:
            return {"status": "no_wa_number"}

        payload = _build_match_alert_payload(
            wa_phone=wa_session.wa_phone_number,
            match_id=match_id,
            job_title=job.title if job else "Role",
            company=job.company_name if job else "Company",
            score_pct=int(match.final_score * 100),
            city=job.location_city if job else None,
            salary_display=job.salary_display if job else None,
        )

        success = _send_waba_message(payload)
        db.execute(
            update(MatchScore)
            .where(MatchScore.id == UUID(match_id))
            .values(alert_sent=True, alerted_at=datetime.now(timezone.utc))
        )
        db.commit()

    return {"status": "sent" if success else "failed", "match_id": match_id}


# ── Application receipt ───────────────────────────────────────────────────

@celery_app.task(
    name="app.workers.tasks.notify.send_application_receipt",
    queue="match_queue",
    priority=8,
    max_retries=2,
)
def send_application_receipt(application_id: str):
    """Send WhatsApp receipt after successful application submission."""
    from sqlalchemy import select, update
    from datetime import datetime, timezone
    from uuid import UUID
    from app.models.application import Application
    from app.models.job import JobPosting
    from app.models.session import WhatsAppSession

    with get_sync_db() as db:
        app_result = db.execute(
            select(Application).where(Application.id == UUID(application_id))
        ).scalar_one_or_none()

        if not app_result:
            return {"status": "not_found"}

        job = db.execute(
            select(JobPosting).where(JobPosting.id == app_result.job_id)
        ).scalar_one_or_none()

        wa_session = db.execute(
            select(WhatsAppSession).where(
                WhatsAppSession.candidate_id == app_result.candidate_id
            )
        ).scalar_one_or_none()

        if not wa_session or not wa_session.wa_phone_number:
            return {"status": "no_wa_number"}

        payload = _build_receipt_payload(
            wa_phone=wa_session.wa_phone_number,
            job_title=job.title if job else "Role",
            company=job.company_name if job else "Company",
            application_id=application_id,
        )

        success = _send_waba_message(payload)

        db.execute(
            update(Application)
            .where(Application.id == UUID(application_id))
            .values(receipt_sent_at=datetime.now(timezone.utc))
        )
        db.commit()

    return {"status": "sent" if success else "failed"}
