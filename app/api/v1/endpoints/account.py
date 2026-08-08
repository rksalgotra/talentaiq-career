from fastapi import APIRouter, Depends, Request, HTTPException
from app.core.auth import AuthenticatedCandidate, get_current_candidate
from app.core.rate_limit import check_api_rate_limit
from app.core.database import get_db
from app.models.consent import ConsentRecord, ConsentPurpose
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, desc
from datetime import datetime, timezone
import structlog

logger = structlog.get_logger()

router = APIRouter()


@router.post("/consent")
async def record_consent(
    purposes: list[str],
    is_active: bool,
    consent_version: str = "1.0",
    candidate: AuthenticatedCandidate = Depends(get_current_candidate),
    request: Request = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Record consent grant or revocation for one or more purposes.
    Immutable append-only — creates new record, never updates existing.
    Called at onboarding (all purposes, is_active=True) and
    at settings change (specific purpose, is_active=False to revoke).
    """
    valid_purposes = {p.value for p in ConsentPurpose}
    invalid = [p for p in purposes if p not in valid_purposes]
    if invalid:
        raise HTTPException(status_code=400, detail=f"Invalid purposes: {invalid}")

    client_ip = request.client.host if request else None
    user_agent = request.headers.get("user-agent") if request else None
    channel = "web"

    records = []
    for purpose in purposes:
        record = ConsentRecord(
            candidate_id=candidate.candidate_id,
            purpose=purpose,
            is_active=is_active,
            consent_version=consent_version,
            ip_address=client_ip,
            user_agent=user_agent,
            channel=channel,
        )
        records.append(record)
        db.add(record)

    await db.commit()

    logger.info(
        "consent_recorded",
        candidate_id=str(candidate.candidate_id),
        purposes=purposes,
        is_active=is_active,
        version=consent_version,
    )

    return {
        "recorded": len(records),
        "purposes": purposes,
        "is_active": is_active,
    }


@router.get("/consent")
async def get_consent_status(
    candidate: AuthenticatedCandidate = Depends(get_current_candidate),
    db: AsyncSession = Depends(get_db),
):
    """
    Returns current consent status for all purposes.
    For each purpose, returns the most recent record's is_active state.
    """
    result = await db.execute(
        select(ConsentRecord)
        .where(ConsentRecord.candidate_id == candidate.candidate_id)
        .order_by(desc(ConsentRecord.created_at))
    )
    records = result.scalars().all()

    # Latest record per purpose
    seen = {}
    for record in records:
        if record.purpose not in seen:
            seen[record.purpose] = record.is_active

    return {
        "candidate_id": str(candidate.candidate_id),
        "consent_status": seen,
        "all_purposes": [p.value for p in ConsentPurpose],
    }


@router.get("/export")
async def export_data(
    candidate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    """
    DPDP 2023 — Right of access and portability.
    Returns all data held for the candidate as JSON.
    Excludes encrypted PII fields (returned as redacted placeholders).
    """
    from app.models.application import Application
    from app.models.candidate import Candidate, CandidateProfile, CandidatePreferences

    candidate_result = await db.execute(
        select(Candidate).where(Candidate.id == candidate.candidate_id)
    )
    c = candidate_result.scalar_one_or_none()

    apps_result = await db.execute(
        select(Application).where(Application.candidate_id == candidate.candidate_id)
    )
    apps = apps_result.scalars().all()

    return {
        "export_generated_at": datetime.now(timezone.utc).isoformat(),
        "candidate": {
            "id": str(c.id),
            "first_name": c.first_name,
            "last_name": c.last_name,
            "email": "[ENCRYPTED — contact support to retrieve]",
            "phone": "[ENCRYPTED — contact support to retrieve]",
            "city": c.city,
            "plan": c.plan,
            "created_at": c.created_at.isoformat(),
        },
        "applications": [
            {
                "id": str(a.id),
                "job_id": str(a.job_id),
                "status": a.status,
                "applied_at": a.apply_completed_at.isoformat() if a.apply_completed_at else None,
            }
            for a in apps
        ],
        "total_applications": len(apps),
        "note": "Full data export including encrypted fields available within 72 hours on written request per DPDP 2023.",
    }


@router.delete("/delete")
async def request_account_deletion(
    candidate: AuthenticatedCandidate = Depends(get_current_candidate),
    db: AsyncSession = Depends(get_db),
):
    """
    DPDP 2023 — Right of erasure.
    Flags account for deletion. Actual purge runs within 30 days via scheduled job.
    Consent records are retained for 1 year (legal obligation).
    """
    from app.models.candidate import Candidate

    await db.execute(
        update(Candidate)
        .where(Candidate.id == candidate.candidate_id)
        .values(
            is_active=False,
            is_paused=True,
            data_deletion_requested_at=datetime.now(timezone.utc),
        )
    )
    await db.commit()

    logger.info(
        "account_deletion_requested",
        candidate_id=str(candidate.candidate_id),
    )

    return {
        "status": "deletion_scheduled",
        "message": (
            "Your account has been deactivated and scheduled for deletion within 30 days. "
            "Consent records are retained for 1 year as required by DPDP 2023."
        ),
    }


@router.get("/billing")
async def get_billing(
    candidate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    """Return current plan and usage."""
    from app.services.billing_service import get_subscription_usage
    usage = await get_subscription_usage(db, candidate.candidate_id)
    return {
        "plan": usage.plan,
        "applications_used": usage.used,
        "applications_limit": usage.limit,
        "remaining": max(0, usage.limit - usage.used),
        "upgrade_url": "https://career.talentaiq.in/billing",
    }


@router.post("/register")
async def register_candidate(
    first_name: str,
    last_name: str,
    phone: str | None = None,
    city: str | None = None,
    consent_purposes: list[str] = None,
    user=Depends(__import__('app.core.auth', fromlist=['get_verified_supabase_user']).get_verified_supabase_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Creates the candidate record linking a verified Supabase user to
    our DB, and records initial DPDP consent. Called once, right after
    signup/first login, before any candidate row exists.
    """
    from app.services.candidate_service import get_candidate_by_supabase_uid, create_candidate, create_default_preferences
    from app.core.config import settings

    existing = await get_candidate_by_supabase_uid(db, user.supabase_uid)
    if existing:
        raise HTTPException(status_code=409, detail="Candidate already registered")

    candidate = await create_candidate(
        db,
        supabase_uid=user.supabase_uid,
        email=user.email,
        first_name=first_name,
        last_name=last_name,
        phone=phone,
        city=city,
        pii_encryption_key=settings.pii_encryption_key,
    )

    await create_default_preferences(db, candidate.id, city=city)

    if consent_purposes:
        for purpose in consent_purposes:
            db.add(ConsentRecord(
                candidate_id=candidate.id,
                purpose=purpose,
                is_active=True,
                consent_version="1.0",
                channel="web",
            ))
        await db.commit()

    logger.info("candidate_registered", candidate_id=str(candidate.id), supabase_uid=user.supabase_uid)

    return {
        "candidate_id": str(candidate.id),
        "first_name": candidate.first_name,
        "last_name": candidate.last_name,
        "email": user.email,
        "plan": candidate.plan,
        "is_paused": candidate.is_paused,
    }


@router.get("/me")
async def get_me(
    candidate: AuthenticatedCandidate = Depends(get_current_candidate),
    db: AsyncSession = Depends(get_db),
):
    """
    Lightweight candidate existence check — used by the frontend right
    after login to decide dashboard vs onboarding, independent of
    resume/profile completion status.
    """
    from app.models.candidate import Candidate

    result = await db.execute(select(Candidate).where(Candidate.id == candidate.candidate_id))
    c = result.scalar_one_or_none()

    return {
        "candidate_id": str(c.id),
        "first_name": c.first_name,
        "last_name": c.last_name,
        "email": candidate.email,
        "plan": c.plan,
        "is_paused": c.is_paused,
    }
