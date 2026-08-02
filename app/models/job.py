import uuid
import enum
from sqlalchemy import (
    Column, String, Boolean, DateTime, Float, Text,
    Integer, JSON, func, Index, UniqueConstraint
)
from sqlalchemy.dialects.postgresql import UUID, ARRAY
from sqlalchemy.orm import relationship
from pgvector.sqlalchemy import Vector
from app.core.database import Base


class JobSource(str, enum.Enum):
    NAUKRI    = "naukri"
    LINKEDIN  = "linkedin"
    IIMJOBS   = "iimjobs"
    FOUNDIT   = "foundit"
    INSTAHIRE = "instahire"
    DIRECT    = "direct_career_page"
    INDEED    = "indeed_india"


class JobPosting(Base):
    """
    Normalised job posting detected by watch workers.
    jd_vector: embedding of full JD text for pgvector ANN candidate matching.
    dedup_hash: SHA256 of (source, external_job_id) — prevents double-processing.
    """
    __tablename__ = "job_postings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Source identity
    source = Column(String(50), nullable=False)                 # JobSource enum value
    external_job_id = Column(String(500), nullable=False)       # portal's own ID
    dedup_hash = Column(String(64), nullable=False)             # SHA256, used for Redis dedup
    apply_url = Column(Text, nullable=False)
    portal_apply_type = Column(String(50), nullable=True)       # quick_apply|easy_apply|form|email

    # Job details
    title = Column(String(500), nullable=False)
    company_name = Column(String(500), nullable=False)
    company_domain = Column(String(200), nullable=True)         # for referral network lookup
    location_city = Column(String(200), nullable=True)
    location_state = Column(String(200), nullable=True)
    work_mode = Column(String(50), nullable=True)               # remote|hybrid|onsite

    # Salary
    salary_min_lpa = Column(Float, nullable=True)
    salary_max_lpa = Column(Float, nullable=True)
    salary_display = Column(String(200), nullable=True)         # raw portal display string

    # Requirements
    experience_min_years = Column(Float, nullable=True)
    experience_max_years = Column(Float, nullable=True)
    required_skills = Column(ARRAY(String), nullable=True)
    industries = Column(ARRAY(String), nullable=True)

    # Full JD
    jd_text = Column(Text, nullable=True)                       # raw JD text
    jd_keywords = Column(ARRAY(String), nullable=True)          # extracted by Haiku
    open_text_questions = Column(JSON, nullable=True)
    # [{"question": "Why do you want...", "max_words": 100}]

    # Vector
    jd_vector = Column(Vector(1536), nullable=True)

    # Lifecycle
    is_active = Column(Boolean, default=True)
    posted_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    detected_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    matches = relationship("MatchScore", back_populates="job", cascade="all, delete-orphan")
    applications = relationship("Application", back_populates="job")

    __table_args__ = (
        UniqueConstraint("source", "external_job_id", name="uq_job_source_external_id"),
        Index("ix_job_postings_dedup_hash", "dedup_hash"),
        Index("ix_job_postings_active_detected", "is_active", "detected_at"),
        Index("ix_job_postings_company", "company_name"),
        Index("ix_job_postings_source", "source"),
        # HNSW vector index created in migration:
        # CREATE INDEX ON job_postings USING hnsw (jd_vector vector_cosine_ops)
        # WITH (m=16, ef_construction=64);
    )

    def __repr__(self):
        return f"<JobPosting {self.title} @ {self.company_name} [{self.source}]>"
