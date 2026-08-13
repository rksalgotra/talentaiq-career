"""
Tailor worker — uses Claude Sonnet 4.6 to:
1. Extract JD keywords and requirements
2. Rewrite candidate's resume bullets to surface alignment
3. Generate a cover letter / motivation statement
4. Render ATS-clean PDF
5. Store tailored PDF in S3
6. Trigger apply task
"""
import json
import structlog
from app.workers.celery_app import celery_app
from app.workers.db import get_sync_db
from app.core.config import settings

logger = structlog.get_logger()


def _build_tailor_prompt(
    jd_text: str,
    jd_keywords: list[str],
    resume_text: str,
    voice_profile: str,
    candidate_name: str,
    open_text_questions: list[dict],
) -> str:
    """
    System prompt for Claude Sonnet tailoring call.
    Uses prompt caching pattern — static instructions are the cacheable prefix.
    """
    return f"""You are an expert career coach helping Indian BFSI and IT professionals \
tailor their job applications. Your task:

1. RESUME BULLETS — Rewrite the experience bullets from the candidate's resume to \
surface alignment with the job description keywords. Rules:
   - Use ONLY facts from the candidate's original resume — never fabricate
   - Mirror key phrases from the JD naturally — not robotically
   - Quantify impact where the original resume already has numbers
   - Keep India CV format: education-first, 2-3 pages acceptable
   - Each bullet must start with a strong action verb

2. COVER LETTER — Write a 3-paragraph motivation statement (max 150 words):
   - Para 1: Why this role excites the candidate (reference specific JD element)
   - Para 2: Their strongest relevant achievement (from resume facts only)
   - Para 3: Forward-looking sentence + professional close

3. OPEN TEXT ANSWERS — Answer each question in the candidate's voice (see voice profile)

Candidate voice profile: {voice_profile or "Professional, concise, achievement-focused"}
Candidate name: {candidate_name}

JD Keywords to surface: {', '.join(jd_keywords[:20])}

Return ONLY valid JSON with this exact structure:
{{
  "tailored_bullets": [
    {{"company": "Company Name", "role": "Role Title", "bullets": ["bullet 1", "bullet 2"]}}
  ],
  "cover_letter": "full cover letter text",
  "open_text_answers": [
    {{"question": "question text", "answer": "answer text"}}
  ]
}}"""


def _call_claude_tailor(
    jd_text: str,
    jd_keywords: list[str],
    resume_text: str,
    voice_profile: str,
    candidate_name: str,
    open_text_questions: list[dict],
) -> dict:
    """
    Claude Sonnet 4.6 call for resume tailoring.
    Uses prompt caching on the system prompt to reduce cost by ~90% on repeated calls.
    """
    import anthropic

    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

    system_prompt = _build_tailor_prompt(
        jd_text, jd_keywords, resume_text,
        voice_profile, candidate_name, open_text_questions,
    )

    response = client.messages.create(
        model=settings.sonnet_model,
        max_tokens=2000,
        system=[
            {
                "type": "text",
                "text": system_prompt,
                "cache_control": {"type": "ephemeral"},  # prompt caching
            }
        ],
        messages=[
            {
                "role": "user",
                "content": f"JOB DESCRIPTION:\n{jd_text[:3000]}\n\nCANDIDATE RESUME:\n{resume_text[:4000]}"
            }
        ],
    )

    raw = response.content[0].text.strip()
    logger.info("tailor_raw_response", length=len(raw), preview=raw[:300])
    # Strip markdown fences if present
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw)


def _render_pdf(tailored_data: dict, candidate_name: str, job_title: str, company: str) -> bytes:
    """
    Render ATS-clean PDF from tailored resume data.
    ATS-clean rules: no tables, no columns, no images, no headers/footers with text boxes.

    TODO: implement with reportlab or weasyprint
    Returns PDF bytes.
    """
    # Stub — returns empty bytes until PDF renderer is wired
    logger.info("pdf_render_stub", candidate=candidate_name, role=job_title)
    return b""


def _upload_to_s3(pdf_bytes: bytes, candidate_id: str, application_id: str) -> str:
    """Upload tailored PDF to S3. Returns S3 key."""
    import boto3

    if not pdf_bytes:
        return ""

    s3 = boto3.client(
        "s3",
        region_name=settings.s3_region,
        aws_access_key_id=settings.aws_access_key_id,
        aws_secret_access_key=settings.aws_secret_access_key,
    )
    key = f"tailored/{candidate_id}/{application_id}/resume.pdf"
    s3.put_object(
        Bucket=settings.s3_bucket,
        Key=key,
        Body=pdf_bytes,
        ContentType="application/pdf",
        ServerSideEncryption="AES256",
    )
    return key


# ── Main tailor task ──────────────────────────────────────────────────────

@celery_app.task(
    name="app.workers.tasks.tailor.tailor_and_apply",
    bind=True,
    max_retries=2,
    default_retry_delay=120,
    queue="tailor_queue",
    time_limit=180,         # 3 minutes max per tailoring job
)
def tailor_and_apply(self, candidate_id: str, job_id: str):
    """
    1. Load candidate profile + preferences + resume text
    2. Load job posting JD + keywords + open text questions
    3. Call Claude Sonnet to tailor resume bullets + generate cover letter
    4. Render ATS-clean PDF
    5. Upload to S3
    6. Update application record with tailored assets
    7. Trigger apply task
    """
    from sqlalchemy import select, update
    from app.models.candidate import Candidate, CandidateProfile
    from app.models.job import JobPosting
    from app.models.application import Application, ApplicationStatus
    from app.services.candidate_service import get_candidate_by_id
    from uuid import UUID
    import base64

    logger.info("tailor_start", candidate_id=candidate_id, job_id=job_id)

    try:
        with get_sync_db() as db:
            # Load application record
            app_result = db.execute(
                select(Application).where(
                    Application.candidate_id == UUID(candidate_id),
                    Application.job_id == UUID(job_id),
                    Application.status == ApplicationStatus.QUEUED,
                )
            ).scalar_one_or_none()

            if not app_result:
                logger.warning("tailor_no_application", candidate_id=candidate_id, job_id=job_id)
                return {"status": "skipped", "reason": "no_queued_application"}

            application_id = str(app_result.id)

            # Update status → TAILORING
            db.execute(
                update(Application)
                .where(Application.id == app_result.id)
                .values(status=ApplicationStatus.TAILORING)
            )
            db.commit()

            # Load candidate + profile
            candidate = db.execute(
                select(Candidate).where(Candidate.id == UUID(candidate_id))
            ).scalar_one_or_none()

            profile = db.execute(
                select(CandidateProfile).where(
                    CandidateProfile.candidate_id == UUID(candidate_id)
                )
            ).scalar_one_or_none()

            if not candidate or not profile:
                raise ValueError(f"Candidate or profile not found: {candidate_id}")

            # Load job
            job = db.execute(
                select(JobPosting).where(JobPosting.id == UUID(job_id))
            ).scalar_one_or_none()

            if not job:
                raise ValueError(f"Job not found: {job_id}")

            # Decrypt resume text via pgcrypto's pgp_sym_decrypt
            from sqlalchemy import text as sa_text
            decrypt_result = db.execute(
                sa_text(
                    "SELECT pgp_sym_decrypt(resume_text_encrypted::bytea, :pii_key) AS decrypted "
                    "FROM candidate_profiles WHERE candidate_id = :candidate_id"
                ),
                {"pii_key": settings.pii_encryption_key, "candidate_id": UUID(candidate_id)},
            ).fetchone()
            resume_text = decrypt_result.decrypted if decrypt_result else ""

            candidate_name = f"{candidate.first_name} {candidate.last_name}"

            # Call Claude Sonnet
            logger.info("tailor_claude_call", candidate_id=candidate_id, job_id=job_id)
            tailored = _call_claude_tailor(
                jd_text=job.jd_text or "",
                jd_keywords=job.jd_keywords or [],
                resume_text=resume_text,
                voice_profile=profile.voice_profile or "",
                candidate_name=candidate_name,
                open_text_questions=job.open_text_questions or [],
            )

            # Render PDF
            pdf_bytes = _render_pdf(
                tailored, candidate_name, job.title, job.company_name
            )

            # Upload to S3
            s3_key = _upload_to_s3(pdf_bytes, candidate_id, application_id)

            # Update application with tailored assets
            db.execute(
                update(Application)
                .where(Application.id == app_result.id)
                .values(
                    status=ApplicationStatus.APPLYING,
                    tailored_resume_s3_key=s3_key or None,
                    cover_letter_text=tailored.get("cover_letter", ""),
                    open_text_answers=tailored.get("open_text_answers", []),
                )
            )
            db.commit()

            logger.info(
                "tailor_complete",
                candidate_id=candidate_id,
                job_id=job_id,
                application_id=application_id,
                has_pdf=bool(pdf_bytes),
            )

        # Trigger apply worker
        from app.workers.tasks.apply import submit_application
        submit_application.apply_async(
            args=[application_id],
            queue="apply_queue",
            priority=9,             # highest priority — candidate approved this
        )

        return {"status": "tailored", "application_id": application_id}

    except json.JSONDecodeError as e:
        logger.error("tailor_claude_json_error", error=str(e))
        # Don't retry on Claude JSON errors — mark as failed
        with get_sync_db() as db:
            from app.models.application import Application, ApplicationStatus
            db.execute(
                update(Application)
                .where(Application.id == UUID(application_id))
                .values(
                    status=ApplicationStatus.FAILED,
                    error_detail=f"Tailoring JSON parse error: {str(e)}",
                )
            )
            db.commit()
        return {"status": "failed", "reason": "json_parse"}

    except Exception as exc:
        logger.error("tailor_error", candidate_id=candidate_id, job_id=job_id, error=str(exc))
        raise self.retry(exc=exc)
