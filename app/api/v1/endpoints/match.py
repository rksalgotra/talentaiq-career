from fastapi import APIRouter, Depends, Query
from app.core.auth import AuthenticatedCandidate
from app.core.rate_limit import check_api_rate_limit
from app.core.consent import ConsentJobMatching
from app.core.database import get_db
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.models.match import MatchScore
from app.models.job import JobPosting
import structlog

logger = structlog.get_logger()

router = APIRouter()


@router.get("/feed")
async def get_match_feed(
    candidate: AuthenticatedCandidate = Depends(ConsentJobMatching),
    _rate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=20, le=50),
    offset: int = Query(default=0),
):
    """
    Returns paginated list of matched jobs for the candidate's dashboard feed.
    Ordered by final_score descending. Excludes already-applied or skipped.
    """
    result = await db.execute(
        select(MatchScore, JobPosting)
        .join(JobPosting, MatchScore.job_id == JobPosting.id)
        .where(
            MatchScore.candidate_id == candidate.candidate_id,
            MatchScore.candidate_action.is_(None),  # not yet actioned
            JobPosting.is_active == True,
        )
        .order_by(desc(MatchScore.final_score))
        .limit(limit)
        .offset(offset)
    )
    rows = result.all()

    return {
        "matches": [
            {
                "match_id": str(ms.id),
                "job_id": str(job.id),
                "score": round(ms.final_score, 3),
                "score_breakdown": ms.score_breakdown,
                "title": job.title,
                "company": job.company_name,
                "location": job.location_city,
                "work_mode": job.work_mode,
                "salary_display": job.salary_display,
                "source": job.source,
                "detected_at": job.detected_at.isoformat() if job.detected_at else None,
            }
            for ms, job in rows
        ],
        "total": len(rows),
        "offset": offset,
    }


@router.post("/{match_id}/approve")
async def approve_match(
    match_id: str,
    candidate: AuthenticatedCandidate = Depends(ConsentJobMatching),
    _rate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    """
    Candidate approves a match — queues it for tailoring and application.
    """
    from sqlalchemy import update
    from uuid import UUID

    await db.execute(
        update(MatchScore)
        .where(
            MatchScore.id == UUID(match_id),
            MatchScore.candidate_id == candidate.candidate_id,
        )
        .values(candidate_action="approved")
    )
    await db.commit()

    # TODO: enqueue tailor + apply task
    logger.info("match_approved", match_id=match_id, candidate_id=str(candidate.candidate_id))
    return {"status": "approved", "match_id": match_id}


@router.post("/{match_id}/skip")
async def skip_match(
    match_id: str,
    candidate: AuthenticatedCandidate = Depends(ConsentJobMatching),
    _rate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    """Candidate skips a match — removes from feed, does not apply."""
    from sqlalchemy import update
    from uuid import UUID

    await db.execute(
        update(MatchScore)
        .where(
            MatchScore.id == UUID(match_id),
            MatchScore.candidate_id == candidate.candidate_id,
        )
        .values(candidate_action="skipped")
    )
    await db.commit()
    return {"status": "skipped", "match_id": match_id}


@router.get("/preferences")
async def get_preferences(
    candidate: AuthenticatedCandidate = Depends(ConsentJobMatching),
    _rate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    from app.models.candidate import CandidatePreferences
    result = await db.execute(
        select(CandidatePreferences).where(
            CandidatePreferences.candidate_id == candidate.candidate_id
        )
    )
    prefs = result.scalar_one_or_none()
    if not prefs:
        return {"preferences": None}
    return {
        "preferred_cities": prefs.preferred_cities,
        "target_titles": prefs.target_titles,
        "target_industries": prefs.target_industries,
        "blacklisted_companies": prefs.blacklisted_companies,
        "min_salary_lpa": prefs.min_salary_lpa,
        "work_modes": prefs.work_modes,
        "auto_apply_enabled": prefs.auto_apply_enabled,
        "min_match_score_to_alert": prefs.min_match_score_to_alert,
        "apply_mode": prefs.apply_mode,
    }
