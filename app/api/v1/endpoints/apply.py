from fastapi import APIRouter, Depends, Query
from app.core.auth import AuthenticatedCandidate
from app.core.rate_limit import check_api_rate_limit, check_apply_rate_limit, check_plan_quota
from app.core.consent import ConsentAutoApply
from app.core.database import get_db
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, desc
from app.models.application import Application, ApplicationStatus
from app.models.job import JobPosting
from uuid import UUID
import structlog

logger = structlog.get_logger()

router = APIRouter()


@router.post("/queue")
async def queue_application(
    job_id: str,
    # Three rate checks + plan quota + consent all required
    candidate: AuthenticatedCandidate = Depends(ConsentAutoApply),
    _api_rate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    _apply_rate: AuthenticatedCandidate = Depends(check_apply_rate_limit),
    _quota: AuthenticatedCandidate = Depends(check_plan_quota),
    db: AsyncSession = Depends(get_db),
):
    """
    Queue a job application. Creates Application record with status=QUEUED.
    Celery apply worker picks it up, runs tailoring, then submits.

    Guards:
    - Auth (JWT)
    - API rate limit (100/min)
    - Apply rate limit (10/hr)
    - Plan quota (monthly limit)
    - AUTO_APPLY consent
    - Duplicate check (unique constraint on candidate_id + job_id)
    """
    # Verify job exists
    job_result = await db.execute(
        select(JobPosting).where(JobPosting.id == UUID(job_id), JobPosting.is_active == True)
    )
    job = job_result.scalar_one_or_none()
    if not job:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Job posting not found or no longer active.")

    # Check for existing application
    existing = await db.execute(
        select(Application).where(
            Application.candidate_id == candidate.candidate_id,
            Application.job_id == UUID(job_id),
        )
    )
    if existing.scalar_one_or_none():
        from fastapi import HTTPException
        raise HTTPException(status_code=409, detail="You have already applied or queued this role.")

    # Create application record
    application = Application(
        candidate_id=candidate.candidate_id,
        job_id=UUID(job_id),
        status=ApplicationStatus.QUEUED,
    )
    db.add(application)
    await db.commit()
    await db.refresh(application)

    # TODO: enqueue Celery task: tailor_and_apply.delay(str(application.id))
    logger.info(
        "application_queued",
        application_id=str(application.id),
        candidate_id=str(candidate.candidate_id),
        job_id=job_id,
        company=job.company_name,
    )

    return {
        "status": "queued",
        "application_id": str(application.id),
        "job": {"title": job.title, "company": job.company_name},
        "message": "Application queued. We'll notify you on WhatsApp when submitted.",
    }


@router.get("/tracker")
async def get_tracker(
    candidate: AuthenticatedCandidate = Depends(ConsentAutoApply),
    _rate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    db: AsyncSession = Depends(get_db),
    status: str | None = Query(default=None),
    limit: int = Query(default=20, le=50),
    offset: int = Query(default=0),
):
    """
    Paginated application tracker. Optionally filter by status.
    """
    query = (
        select(Application, JobPosting)
        .join(JobPosting, Application.job_id == JobPosting.id)
        .where(Application.candidate_id == candidate.candidate_id)
        .order_by(desc(Application.created_at))
        .limit(limit)
        .offset(offset)
    )
    if status:
        query = query.where(Application.status == status)

    result = await db.execute(query)
    rows = result.all()

    return {
        "applications": [
            {
                "application_id": str(app.id),
                "status": app.status,
                "match_score": app.match_score,
                "title": job.title,
                "company": job.company_name,
                "source": job.source,
                "applied_at": app.apply_completed_at.isoformat() if app.apply_completed_at else None,
                "recruiter_replied": app.recruiter_reply_detected_at is not None,
                "recruiter_sentiment": app.recruiter_reply_sentiment,
                "created_at": app.created_at.isoformat(),
            }
            for app, job in rows
        ],
        "total": len(rows),
        "offset": offset,
    }


@router.post("/pause")
async def pause_agent(
    candidate: AuthenticatedCandidate = Depends(ConsentAutoApply),
    _rate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    """Pause auto-apply agent. Queued tasks are not cancelled — in-flight applies complete."""
    from app.models.candidate import Candidate
    await db.execute(
        update(Candidate)
        .where(Candidate.id == candidate.candidate_id)
        .values(is_paused=True)
    )
    await db.commit()
    return {"status": "paused", "message": "Agent paused. In-progress applications will complete."}


@router.post("/resume-agent")
async def resume_agent(
    candidate: AuthenticatedCandidate = Depends(ConsentAutoApply),
    _rate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    """Resume auto-apply agent."""
    from app.models.candidate import Candidate
    await db.execute(
        update(Candidate)
        .where(Candidate.id == candidate.candidate_id)
        .values(is_paused=False)
    )
    await db.commit()
    return {"status": "active", "message": "Agent resumed. New matches will be processed."}


@router.get("/{application_id}/receipt")
async def get_receipt(
    application_id: str,
    candidate: AuthenticatedCandidate = Depends(ConsentAutoApply),
    _rate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    """Return the submission receipt for a specific application."""
    from app.models.application import ApplicationReceipt
    result = await db.execute(
        select(ApplicationReceipt)
        .join(Application, ApplicationReceipt.application_id == Application.id)
        .where(
            Application.id == UUID(application_id),
            Application.candidate_id == candidate.candidate_id,
        )
    )
    receipt = result.scalar_one_or_none()
    if not receipt:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Receipt not found.")
    return {
        "application_id": application_id,
        "submitted_at": receipt.submitted_at.isoformat(),
        "fields_submitted": receipt.fields_submitted,
        "files_attached": receipt.files_attached,
        "portal_response": receipt.portal_response_raw,
    }
