import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Boolean, DateTime, Integer, Float,
    Text, ForeignKey, JSON, func, Index
)
from sqlalchemy.dialects.postgresql import UUID, ARRAY
from sqlalchemy.orm import relationship
from pgvector.sqlalchemy import Vector
from app.core.database import Base


class Candidate(Base):
    """
    Core identity table. PII columns (email, phone) stored encrypted
    via pgcrypto pgp_sym_encrypt — never plaintext in DB.
    candidate_id is the foreign key used by every other table.
    """
    __tablename__ = "candidates"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    supabase_uid = Column(String(255), unique=True, nullable=False, index=True)

    # PII — stored as bytea, encrypted with pgp_sym_encrypt
    # Application layer encrypts before INSERT, decrypts on SELECT
    email_encrypted = Column("email_encrypted", Text, nullable=False)
    phone_encrypted = Column("phone_encrypted", Text, nullable=True)

    # Non-PII searchable fields
    first_name = Column(String(100), nullable=False)
    last_name = Column(String(100), nullable=False)
    city = Column(String(100), nullable=True)
    state = Column(String(100), nullable=True)

    # Account state
    is_active = Column(Boolean, default=True, nullable=False)
    is_paused = Column(Boolean, default=False, nullable=False)  # agent paused by candidate
    plan = Column(String(50), default="free", nullable=False)   # free | starter | pro | power

    # DPDP
    data_deletion_requested_at = Column(DateTime(timezone=True), nullable=True)
    last_active_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    profile = relationship("CandidateProfile", back_populates="candidate", uselist=False, cascade="all, delete-orphan")
    preferences = relationship("CandidatePreferences", back_populates="candidate", uselist=False, cascade="all, delete-orphan")
    consents = relationship("ConsentRecord", back_populates="candidate", cascade="all, delete-orphan")
    applications = relationship("Application", back_populates="candidate", cascade="all, delete-orphan")
    matches = relationship("MatchScore", back_populates="candidate", cascade="all, delete-orphan")
    subscription = relationship("Subscription", back_populates="candidate", uselist=False, cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_candidates_supabase_uid", "supabase_uid"),
        Index("ix_candidates_active", "is_active", "is_paused"),
    )

    def __repr__(self):
        return f"<Candidate {self.id} {self.first_name}>"


class CandidateProfile(Base):
    """
    Structured resume data parsed from uploaded CV.
    resume_vector: 1536-dim embedding of full resume text for pgvector ANN match.
    resume_text_encrypted: full parsed text — PII-encrypted at rest.
    """
    __tablename__ = "candidate_profiles"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    candidate_id = Column(UUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, unique=True)

    # Resume storage
    resume_s3_key = Column(String(500), nullable=True)          # original upload
    resume_text_encrypted = Column(Text, nullable=True)         # parsed text, encrypted
    resume_parsed_at = Column(DateTime(timezone=True), nullable=True)

    # Structured fields (non-PII, searchable)
    total_experience_years = Column(Float, nullable=True)
    current_title = Column(String(200), nullable=True)
    current_company = Column(String(200), nullable=True)
    current_salary_lpa = Column(Float, nullable=True)           # lakhs per annum
    expected_salary_min_lpa = Column(Float, nullable=True)
    expected_salary_max_lpa = Column(Float, nullable=True)

    # Education (stored as JSON array for flexibility)
    education = Column(JSON, nullable=True)
    # [{institute, degree, field, year, percentage, cgpa, is_premier}]

    # Skills (array for pg_trgm fuzzy search)
    skills = Column(ARRAY(String), nullable=True)
    certifications = Column(ARRAY(String), nullable=True)

    # pgvector embedding — 1536 dims (text-embedding-3-small or equivalent)
    resume_vector = Column(Vector(1536), nullable=True)

    # India-specific flags
    has_premier_institute = Column(Boolean, default=False)      # IIT/NIT/IIM/BITS
    notice_period_days = Column(Integer, nullable=True)
    work_mode_preference = Column(String(50), nullable=True)    # remote|hybrid|onsite

    # Voice profile for tailoring (non-PII summary for Claude prompts)
    voice_profile = Column(Text, nullable=True)
    # "Experienced risk analyst, concise bullet style, BFSI domain..."

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    candidate = relationship("Candidate", back_populates="profile")

    __table_args__ = (
        Index("ix_candidate_profiles_candidate_id", "candidate_id"),
        # pgvector HNSW index created in migration (not via SQLAlchemy)
    )


class CandidatePreferences(Base):
    """
    Job preferences — what the agent uses to filter matches before scoring.
    """
    __tablename__ = "candidate_preferences"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    candidate_id = Column(UUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, unique=True)

    # Location
    preferred_cities = Column(ARRAY(String), nullable=True)     # ["Bengaluru", "Mumbai"]
    open_to_relocation = Column(Boolean, default=False)

    # Role
    target_titles = Column(ARRAY(String), nullable=True)
    target_industries = Column(ARRAY(String), nullable=True)    # ["BFSI", "Fintech"]
    target_companies = Column(ARRAY(String), nullable=True)     # explicit wish-list
    blacklisted_companies = Column(ARRAY(String), nullable=True)# never apply here

    # Salary
    min_salary_lpa = Column(Float, nullable=True)

    # Work mode
    work_modes = Column(ARRAY(String), nullable=True)           # ["hybrid", "remote"]

    # Agent settings
    auto_apply_enabled = Column(Boolean, default=False)         # true = fully autonomous
    min_match_score_to_alert = Column(Float, default=0.70)
    min_match_score_to_auto_apply = Column(Float, default=0.80)
    max_applications_per_day = Column(Integer, default=20)
    apply_mode = Column(String(50), default="approve_first")    # approve_first | auto

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    candidate = relationship("Candidate", back_populates="preferences")
