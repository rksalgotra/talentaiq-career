import uuid
from sqlalchemy import Column, String, DateTime, JSON, ForeignKey, func, Index
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base


class WhatsAppSession(Base):
    """
    Tracks active WA conversation state per candidate.
    Used to route inbound replies to the right pending action.
    Also stored in Redis (TTL 1h) for fast lookup — DB is the fallback.
    """
    __tablename__ = "whatsapp_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    candidate_id = Column(UUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False)
    wa_phone_number = Column(String(20), nullable=False)        # candidate's WA number (encrypted in prod)

    pending_action = Column(String(100), nullable=True)         # apply_confirm|pause_confirm
    pending_context = Column(JSON, nullable=True)               # {job_id, match_score, ...}

    last_message_at = Column(DateTime(timezone=True), nullable=True)
    window_expires_at = Column(DateTime(timezone=True), nullable=True)  # 24h free window

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_wa_sessions_candidate", "candidate_id"),
        Index("ix_wa_sessions_phone", "wa_phone_number"),
    )
