from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
from app.core.auth import AuthenticatedCandidate
from app.core.rate_limit import check_api_rate_limit
from app.core.consent import ConsentResumeStorage
from app.core.database import get_db
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

logger = structlog.get_logger()

router = APIRouter()

# All resume endpoints require:
# 1. Valid JWT (via check_api_rate_limit → get_current_candidate)
# 2. API rate limit (100 req/min)
# 3. RESUME_STORAGE consent


@router.post("/upload")
async def upload_resume(
    file: UploadFile = File(...),
    candidate: AuthenticatedCandidate = Depends(ConsentResumeStorage),
    _rate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    """
    Upload and parse resume PDF/DOCX.
    Stores original in S3, parses into structured profile,
    generates 1536-dim embedding for pgvector matching.
    """
    if file.content_type not in [
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ]:
        raise HTTPException(status_code=400, detail="Only PDF and DOCX files are accepted.")

    content = await file.read()
    if len(content) > 5 * 1024 * 1024:  # 5MB
        raise HTTPException(status_code=400, detail="File size must be under 5MB.")

    # TODO: wire to ResumeParserService
    logger.info("resume_upload_received", candidate_id=str(candidate.candidate_id), filename=file.filename)
    return JSONResponse({"status": "queued", "message": "Resume received. Parsing in progress."})


@router.get("/profile")
async def get_profile(
    candidate: AuthenticatedCandidate = Depends(ConsentResumeStorage),
    _rate: AuthenticatedCandidate = Depends(check_api_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    """Return candidate's parsed profile."""
    from app.services.candidate_service import get_candidate_with_profile
    _, profile = await get_candidate_with_profile(db, candidate.candidate_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found. Please upload your resume first.")
    return {
        "candidate_id": str(candidate.candidate_id),
        "current_title": profile.current_title,
        "current_company": profile.current_company,
        "total_experience_years": profile.total_experience_years,
        "skills": profile.skills or [],
        "has_premier_institute": profile.has_premier_institute,
        "resume_parsed_at": profile.resume_parsed_at,
    }


@router.get("/export")
async def export_resume(
    candidate: AuthenticatedCandidate = Depends(ConsentResumeStorage),
    _rate: AuthenticatedCandidate = Depends(check_api_rate_limit),
):
    """Return pre-signed S3 URL to download original uploaded resume."""
    # TODO: wire to S3 service
    return JSONResponse({"status": "not_implemented"})
