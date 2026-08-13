import uuid
import enum
from sqlalchemy import (
    Column, String, Boolean, DateTime, Float, Text,
    Integer, JSON, ForeignKey, Enum, func, Index, UniqueConstraint
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.core.database import Base


class ApplicationStatus(str, enum.Enum):
    QUEUED       = "queued"          # approved by candidate, waiting for worker
    TAILORING    = "tailoring"       # Claude generating tailored CV + cover letter
    APPLYING     = "applying"        # Playwright submitting form
    APPLIED      = "applied"         # submission confirmed
    VIEWED       = "viewed"          # recruiter opened application (portal signal)
    REPLIED      = "replied"         # recruiter email detected
    SCREENING    = "screening"       # positive reply — phone screen booked
    INTERVIEW    = "interview"       # interview confirmed
    OFFER        = "offer"           # offer received
    REJECTED     = "rejected"        # explicit rejection detected
    WITHDRAWN    = "withdrawn"       # candidate withdrew
    FAILED       = "failed"          # apply worker error after max retries


class Application(Base):
    """
    One row per application attempt. candidate_id + job_id must be unique
    to prevent double-apply to the same role.
    """
    __tablename__ = "applications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    candidate_id = Column(UUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False)
    job_id = Column(UUID(as_uuid=True), ForeignKey("job_postings.id"), nullable=False)

    status = Column(
        Enum(ApplicationStatus, name="application_status", values_callable=lambda x: [e.value for e in x]),
        default=ApplicationStatus.QUEUED, nullable=False,
    )
    match_score = Column(Float, nullable=True)                  # score at time of apply

    # Tailored assets
    tailored_resume_s3_key = Column(String(500), nullable=True) # tailored PDF in S3
    cover_letter_text = Column(Text, nullable=True)             # generated cover letter
    open_text_answers = Column(JSON, nullable=True)
    # [{"question": "...", "answer": "..."}]

    # Apply execution
    apply_started_at = Column(DateTime(timezone=True), nullable=True)
    apply_completed_at = Column(DateTime(timezone=True), nullable=True)
    portal_confirmation_id = Column(String(500), nullable=True) # portal's reference number
    apply_worker_id = Column(String(200), nullable=True)        # which Celery worker ran this
    retry_count = Column(Integer, default=0)
    error_detail = Column(Text, nullable=True)                  # last error if failed

    # Recruiter response tracking
    recruiter_reply_detected_at = Column(DateTime(timezone=True), nullable=True)
    recruiter_reply_sentiment = Column(String(50), nullable=True) # positive|negative|neutral
    recruiter_email_subject = Column(Text, nullable=True)

    # WhatsApp notification
    alert_sent_at = Column(DateTime(timezone=True), nullable=True)
    receipt_sent_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    candidate = relationship("Candidate", back_populates="applications")
    job = relationship("JobPosting", back_populates="applications")
    receipt = relationship("ApplicationReceipt", back_populates="application", uselist=False, cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("candidate_id", "job_id", name="uq_application_candidate_job"),
        Index("ix_applications_candidate_status", "candidate_id", "status"),
        Index("ix_applications_status_created", "status", "created_at"),
        Index("ix_applications_candidate_created", "candidate_id", "created_at"),
    )

    def __repr__(self):
        return f"<Application {self.candidate_id} → {self.job_id} [{self.status}]>"


class ApplicationReceipt(Base):
    """
    Immutable receipt of every field submitted — audit trail and candidate record.
    """
    __tablename__ = "application_receipts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, unique=True)

    # Snapshot of what was submitted
    fields_submitted = Column(JSON, nullable=True)              # {field_name: value}
    files_attached = Column(JSON, nullable=True)                # [{name, s3_key, size_bytes}]
    portal_response_raw = Column(Text, nullable=True)           # raw HTML/JSON confirmation
    submitted_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    application = relationship("Application", back_populates="receipt")
