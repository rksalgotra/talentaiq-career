import io
import json
import uuid as uuid_lib
from datetime import datetime, timezone

import boto3
from pypdf import PdfReader
from docx import Document as DocxDocument
from anthropic import Anthropic
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
import structlog

logger = structlog.get_logger()

_anthropic_client = Anthropic(api_key=settings.anthropic_api_key)

_embedding_model = None


def _get_embedding_model():
    """Lazy-load the local embedding model (loaded once, reused across requests)."""
    global _embedding_model
    if _embedding_model is None:
        from sentence_transformers import SentenceTransformer
        logger.info("loading_embedding_model", model="all-MiniLM-L6-v2")
        _embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
    return _embedding_model


def generate_embedding(text_content: str) -> list[float]:
    """Generate a 384-dim embedding vector for the given text."""
    model = _get_embedding_model()
    vector = model.encode(text_content[:8000], normalize_embeddings=True)
    return vector.tolist()


def _get_s3_client():
    return boto3.client(
        "s3",
        aws_access_key_id=settings.aws_access_key_id,
        aws_secret_access_key=settings.aws_secret_access_key,
        region_name=settings.s3_region,
    )


def extract_text(content: bytes, content_type: str) -> str:
    """Extract raw text from a PDF or DOCX resume."""
    if content_type == "application/pdf":
        reader = PdfReader(io.BytesIO(content))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    elif content_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        doc = DocxDocument(io.BytesIO(content))
        return "\n".join(p.text for p in doc.paragraphs)
    else:
        raise ValueError(f"Unsupported content type: {content_type}")


def upload_to_s3(content: bytes, candidate_id: str, filename: str) -> str:
    """Upload the original resume file to S3. Returns the S3 key."""
    ext = filename.rsplit(".", 1)[-1] if "." in filename else "bin"
    key = f"resumes/{candidate_id}/{uuid_lib.uuid4()}.{ext}"

    s3 = _get_s3_client()
    s3.put_object(
        Bucket=settings.s3_bucket,
        Key=key,
        Body=content,
        ServerSideEncryption="AES256",
    )
    return key


EXTRACTION_PROMPT = """You are extracting structured fields from a resume's raw text. \
Return ONLY valid JSON, no preamble, no markdown fences, matching exactly this shape:

{
  "current_title": string or null,
  "current_company": string or null,
  "total_experience_years": number or null,
  "skills": [string, ...],
  "certifications": [string, ...],
  "education": [
    {"institute": string, "degree": string, "field": string or null, "year": number or null, "is_premier": boolean}
  ],
  "has_premier_institute": boolean,
  "voice_profile": string
}

"has_premier_institute" is true if any education entry is from IIT, NIT, IIM, BITS Pilani, or similarly \
top-tier Indian institutes. "voice_profile" is a 1-2 sentence summary of the candidate's professional \
tone/domain (e.g. "Experienced risk analyst, concise bullet style, BFSI domain") for use in later AI writing tasks.

Resume text:
---
{resume_text}
---"""


def extract_structured_profile(resume_text: str) -> dict:
    """Use Claude to extract structured fields from resume text."""
    truncated = resume_text[:15000]

    response = _anthropic_client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2000,
        messages=[{
            "role": "user",
            "content": EXTRACTION_PROMPT.replace("{resume_text}", truncated),
        }],
    )

    raw = response.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()

    return json.loads(raw)


async def save_profile(
    db: AsyncSession,
    candidate_id: uuid_lib.UUID,
    s3_key: str,
    resume_text: str,
    fields: dict,
    pii_encryption_key: str,
    embedding: list[float] | None = None,
) -> None:
    """Upsert candidate_profiles with parsed resume data."""
    existing = await db.execute(
        text("SELECT id FROM candidate_profiles WHERE candidate_id = :cid"),
        {"cid": candidate_id},
    )
    row = existing.scalar_one_or_none()

    education_json = json.dumps(fields.get("education") or [])
    skills = fields.get("skills") or []
    certifications = fields.get("certifications") or []

    if row:
        await db.execute(
            text("""
                UPDATE candidate_profiles SET
                    resume_s3_key = :s3_key,
                    resume_text_encrypted = pgp_sym_encrypt(:resume_text, :pii_key),
                    resume_parsed_at = now(),
                    current_title = :current_title,
                    current_company = :current_company,
                    total_experience_years = :total_experience_years,
                    education = CAST(:education AS json),
                    skills = :skills,
                    certifications = :certifications,
                    has_premier_institute = :has_premier_institute,
                    voice_profile = :voice_profile,
                    resume_vector = CAST(:embedding AS vector),
                    updated_at = now()
                WHERE candidate_id = :candidate_id
            """),
            {
                "s3_key": s3_key,
                "resume_text": resume_text,
                "pii_key": pii_encryption_key,
                "current_title": fields.get("current_title"),
                "current_company": fields.get("current_company"),
                "total_experience_years": fields.get("total_experience_years"),
                "education": education_json,
                "skills": skills,
                "certifications": certifications,
                "has_premier_institute": fields.get("has_premier_institute", False),
                "voice_profile": fields.get("voice_profile"),
                "embedding": str(embedding) if embedding else None,
                "candidate_id": candidate_id,
            },
        )
    else:
        await db.execute(
            text("""
                INSERT INTO candidate_profiles (
                    id, candidate_id, resume_s3_key, resume_text_encrypted, resume_parsed_at,
                    current_title, current_company, total_experience_years,
                    education, skills, certifications, has_premier_institute, voice_profile,
                    resume_vector, created_at, updated_at
                ) VALUES (
                    :id, :candidate_id, :s3_key, pgp_sym_encrypt(:resume_text, :pii_key), now(),
                    :current_title, :current_company, :total_experience_years,
                    CAST(:education AS json), :skills, :certifications, :has_premier_institute, :voice_profile,
                    CAST(:embedding AS vector), now(), now()
                )
            """),
            {
                "id": uuid_lib.uuid4(),
                "candidate_id": candidate_id,
                "s3_key": s3_key,
                "resume_text": resume_text,
                "pii_key": pii_encryption_key,
                "current_title": fields.get("current_title"),
                "current_company": fields.get("current_company"),
                "total_experience_years": fields.get("total_experience_years"),
                "education": education_json,
                "skills": skills,
                "certifications": certifications,
                "has_premier_institute": fields.get("has_premier_institute", False),
                "voice_profile": fields.get("voice_profile"),
                "embedding": str(embedding) if embedding else None,
            },
        )

    await db.commit()


async def process_resume(
    db: AsyncSession,
    candidate_id: uuid_lib.UUID,
    filename: str,
    content: bytes,
    content_type: str,
    pii_encryption_key: str,
) -> dict:
    """Full pipeline: extract text -> upload to S3 -> Claude structuring -> save."""
    resume_text = extract_text(content, content_type)

    if not resume_text.strip():
        raise ValueError("Could not extract any text from the uploaded file.")

    s3_key = upload_to_s3(content, str(candidate_id), filename)
    fields = extract_structured_profile(resume_text)
    embedding = generate_embedding(resume_text)

    await save_profile(db, candidate_id, s3_key, resume_text, fields, pii_encryption_key, embedding)

    logger.info(
        "resume_processed",
        candidate_id=str(candidate_id),
        s3_key=s3_key,
        title=fields.get("current_title"),
    )

    return fields
