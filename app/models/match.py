import uuid
from sqlalchemy import Column, Float, DateTime, String, Boolean, JSON, ForeignKey, func, Index, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.core.database import Base


class MatchScore(Base):
    """
    Pre-computed match between candidate and job.
    Created by match worker. Drives the candidate's match feed.
    """
    __tablename__ = "match_scores"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    candidate_id = Column(UUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False)
    job_id = Column(UUID(as_uuid=True), ForeignKey("job_postings.id", ondelete="CASCADE"), nullable=False)

    # Scores
    vector_score = Column(Float, nullable=False)                # raw cosine similarity
    final_score = Column(Float, nullable=False)                 # after hard-filter adjustments
    score_breakdown = Column(JSON, nullable=True)
    # {"skills": 0.82, "experience": 0.75, "location": 1.0, "salary": 0.9}

    # Decision
    candidate_action = Column(String(50), nullable=True)        # approved|skipped|auto_applied
    alert_sent = Column(Boolean, default=False)
    alerted_at = Column(DateTime(timezone=True), nullable=True)
    action_taken_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    candidate = relationship("Candidate", back_populates="matches")
    job = relationship("JobPosting", back_populates="matches")

    __table_args__ = (
        UniqueConstraint("candidate_id", "job_id", name="uq_match_candidate_job"),
        Index("ix_match_scores_candidate_score", "candidate_id", "final_score"),
        Index("ix_match_scores_alert_pending", "alert_sent", "final_score"),
    )
