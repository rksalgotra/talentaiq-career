from fastapi import HTTPException, Depends
from uuid import UUID
from app.core.auth import AuthenticatedCandidate, get_current_candidate
from app.core.database import AsyncSessionLocal
from app.models.consent import ConsentPurpose
import structlog

logger = structlog.get_logger()


async def _has_active_consent(candidate_id: UUID, purpose: ConsentPurpose) -> bool:
    """
    Check if candidate has active consent for a given purpose.
    Queries consent_records for the latest record for this purpose.
    Returns True only if the most recent record has is_active=True.
    """
    from sqlalchemy import select, desc
    from app.models.consent import ConsentRecord

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(ConsentRecord)
            .where(
                ConsentRecord.candidate_id == candidate_id,
                ConsentRecord.purpose == purpose.value,
            )
            .order_by(desc(ConsentRecord.created_at))
            .limit(1)
        )
        record = result.scalar_one_or_none()

    if not record:
        return False
    return record.is_active


def require_consent(*purposes: ConsentPurpose):
    """
    FastAPI dependency factory — returns a dependency that checks
    all listed consent purposes for the authenticated candidate.

    Usage:
        @router.post("/resume/upload")
        async def upload_resume(
            candidate: AuthenticatedCandidate = Depends(
                require_consent(ConsentPurpose.RESUME_STORAGE)
            )
        ):

    Raises 403 with redirect URL if any required consent is missing or revoked.
    """
    async def _check(
        candidate: AuthenticatedCandidate = Depends(get_current_candidate),
    ) -> AuthenticatedCandidate:
        missing = []
        for purpose in purposes:
            has_consent = await _has_active_consent(candidate.candidate_id, purpose)
            if not has_consent:
                missing.append(purpose.value)
                logger.warning(
                    "consent_check_failed",
                    candidate_id=str(candidate.candidate_id),
                    purpose=purpose.value,
                )

        if missing:
            raise HTTPException(
                status_code=403,
                detail={
                    "error": "consent_required",
                    "missing_purposes": missing,
                    "action": "Please grant the required permissions to continue.",
                    "consent_url": "https://career.talentaiq.in/consent",
                },
            )

        return candidate

    return _check


# ── Pre-built consent dependencies for each endpoint family ───────────────
# Import and use these directly in routers for clarity.

ConsentResumeStorage = require_consent(ConsentPurpose.RESUME_STORAGE)

ConsentJobMatching = require_consent(
    ConsentPurpose.RESUME_STORAGE,
    ConsentPurpose.JOB_MATCHING,
)

ConsentAutoApply = require_consent(
    ConsentPurpose.RESUME_STORAGE,
    ConsentPurpose.JOB_MATCHING,
    ConsentPurpose.AUTO_APPLY,
)

ConsentWhatsApp = require_consent(ConsentPurpose.WHATSAPP_ALERTS)

ConsentEmailTracking = require_consent(ConsentPurpose.EMAIL_TRACKING)

ConsentReferral = require_consent(
    ConsentPurpose.LINKEDIN_IMPORT,
    ConsentPurpose.REFERRAL_ACTIVATION,
)
