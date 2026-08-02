from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from uuid import UUID
from datetime import datetime, timezone
from app.models.candidate import Candidate, CandidateProfile, CandidatePreferences
import structlog

logger = structlog.get_logger()


async def get_candidate_by_supabase_uid(
    db: AsyncSession,
    supabase_uid: str,
) -> Candidate | None:
    result = await db.execute(
        select(Candidate).where(Candidate.supabase_uid == supabase_uid)
    )
    return result.scalar_one_or_none()


async def get_candidate_by_id(
    db: AsyncSession,
    candidate_id: UUID,
) -> Candidate | None:
    result = await db.execute(
        select(Candidate).where(Candidate.id == candidate_id)
    )
    return result.scalar_one_or_none()


async def update_last_active(
    db: AsyncSession,
    candidate_id: UUID,
) -> None:
    await db.execute(
        update(Candidate)
        .where(Candidate.id == candidate_id)
        .values(last_active_at=datetime.now(timezone.utc))
    )
    await db.commit()


async def get_candidate_with_profile(
    db: AsyncSession,
    candidate_id: UUID,
) -> tuple[Candidate | None, CandidateProfile | None]:
    candidate_result = await db.execute(
        select(Candidate).where(Candidate.id == candidate_id)
    )
    candidate = candidate_result.scalar_one_or_none()
    if not candidate:
        return None, None

    profile_result = await db.execute(
        select(CandidateProfile).where(CandidateProfile.candidate_id == candidate_id)
    )
    profile = profile_result.scalar_one_or_none()
    return candidate, profile
