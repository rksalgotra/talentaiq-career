import uuid
import enum
from datetime import datetime
from sqlalchemy import Column, String, Boolean, DateTime, Text, ForeignKey, Enum, func, Index
from sqlalchemy.dialects.postgresql import UUID, INET
from sqlalchemy.orm import relationship
from app.core.database import Base


class ConsentPurpose(str, enum.Enum):
    RESUME_STORAGE       = "resume_storage"
    JOB_MATCHING         = "job_matching"
    AUTO_APPLY           = "auto_apply"
    WHATSAPP_ALERTS      = "whatsapp_alerts"
    EMAIL_TRACKING       = "email_tracking"
    LINKEDIN_IMPORT      = "linkedin_import"
    REFERRAL_ACTIVATION  = "referral_activation"
    ANALYTICS            = "analytics"


class ConsentRecord(Base):
    """
    DPDP 2023 — one record per purpose per candidate.
    Immutable append-only log: revocation creates a new record with
    is_active=False rather than updating the existing one.
    """
    __tablename__ = "consent_records"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    candidate_id = Column(UUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False)

    purpose = Column(
        Enum(ConsentPurpose, name="consent_purpose", values_callable=lambda obj: [e.value for e in obj]),
        nullable=False,
    )
    is_active = Column(Boolean, nullable=False)                 # True = consented, False = revoked

    # Audit fields — required by DPDP
    consent_version = Column(String(20), nullable=False)        # policy version e.g. "1.0"
    ip_address = Column(INET, nullable=True)
    user_agent = Column(Text, nullable=True)
    channel = Column(String(50), nullable=False)                # web | whatsapp | api

    # Retention — keep for 1 year even after account deletion (legal obligation)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    candidate = relationship("Candidate", back_populates="consents")

    __table_args__ = (
        Index("ix_consent_candidate_purpose", "candidate_id", "purpose"),
        Index("ix_consent_active", "candidate_id", "purpose", "is_active"),
    )

    def __repr__(self):
        return f"<Consent {self.candidate_id} {self.purpose} active={self.is_active}>"
