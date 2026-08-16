from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from uuid import UUID
import uuid as uuid_lib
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


async def create_candidate(
    db: AsyncSession,
    supabase_uid: str,
    email: str,
    first_name: str,
    last_name: str,
    phone: str | None,
    city: str | None,
    pii_encryption_key: str,
) -> Candidate:
    """
    Creates a new candidate row. Email/phone are encrypted at the
    database layer via pgcrypto's pgp_sym_encrypt before storage.
    """
    from sqlalchemy import text
    import uuid as uuid_lib

    candidate_id = uuid_lib.uuid4()

    await db.execute(
        text("""
            INSERT INTO candidates (
                id, supabase_uid, email_encrypted, phone_encrypted,
                first_name, last_name, city, is_active, is_paused, plan,
                created_at, updated_at
            ) VALUES (
                :id, :supabase_uid,
                pgp_sym_encrypt(:email, :pii_key),
                CASE WHEN CAST(:phone AS TEXT) IS NULL THEN NULL ELSE pgp_sym_encrypt(CAST(:phone AS TEXT), :pii_key) END,
                :first_name, :last_name, :city, true, false, 'free',
                now(), now()
            )
        """),
        {
            "id": candidate_id,
            "supabase_uid": supabase_uid,
            "email": email,
            "phone": phone,
            "pii_key": pii_encryption_key,
            "first_name": first_name,
            "last_name": last_name,
            "city": city,
        },
    )
    await db.commit()

    return await get_candidate_by_id(db, candidate_id)


async def create_default_preferences(
    db: AsyncSession,
    candidate_id: uuid_lib.UUID,
    city: str | None = None,
) -> None:
    """
    Creates a sensible default CandidatePreferences row so new candidates
    start receiving matches immediately, without requiring a separate
    preferences-setup step. Candidate can refine these later in Settings.
    """
    from sqlalchemy import text

    await db.execute(
        text("""
            INSERT INTO candidate_preferences (
                id, candidate_id, preferred_cities, open_to_relocation,
                work_modes, auto_apply_enabled,
                min_match_score_to_alert, min_match_score_to_auto_apply,
                max_applications_per_day, apply_mode,
                created_at, updated_at
            ) VALUES (
                :id, :candidate_id,
                CASE WHEN CAST(:city AS TEXT) IS NULL THEN NULL ELSE ARRAY[CAST(:city AS TEXT)] END,
                true,
                ARRAY['hybrid', 'remote', 'onsite'], false,
                0.50, 0.85,
                20, 'approve_first',
                now(), now()
            )
        """),
        {
            "id": uuid_lib.uuid4(),
            "candidate_id": candidate_id,
            "city": city,
        },
    )
    await db.commit()
