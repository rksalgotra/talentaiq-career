import uuid
import enum
from sqlalchemy import Column, String, DateTime, Text, ForeignKey, Enum, func, Index
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base


class ReferralStatus(str, enum.Enum):
    DRAFTED   = "drafted"
    SENT      = "sent"
    RESPONDED = "responded"
    EXPIRED   = "expired"


class ReferralRequest(Base):
    """
    Tracks referral outreach — candidate → connection at target company.
    """
    __tablename__ = "referral_requests"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    candidate_id = Column(UUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False)
    job_id = Column(UUID(as_uuid=True), ForeignKey("job_postings.id"), nullable=False)

    # Connection details (non-PII — LinkedIn public profile)
    connection_linkedin_id = Column(String(200), nullable=True)
    connection_name = Column(String(200), nullable=True)
    connection_title = Column(String(300), nullable=True)
    connection_company = Column(String(300), nullable=True)
    connection_strength_score = Column(String(20), nullable=True)  # strong|medium|weak

    # Message
    drafted_message = Column(Text, nullable=True)
    channel = Column(String(50), nullable=True)                 # linkedin_dm | whatsapp

    status = Column(
        Enum(ReferralStatus, name="referral_status", values_callable=lambda x: [e.value for e in x]),
        default=ReferralStatus.DRAFTED, nullable=False,
    )
    sent_at = Column(DateTime(timezone=True), nullable=True)
    reminder_sent_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_referral_candidate_job", "candidate_id", "job_id"),
        Index("ix_referral_status", "status", "created_at"),
    )
