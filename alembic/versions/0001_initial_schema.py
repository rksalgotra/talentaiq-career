"""Initial schema — all tables, pgvector indexes, DPDP retention trigger

Revision ID: 0001
Revises: 
Create Date: 2026-07-04
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import pgvector.sqlalchemy

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Extensions ──────────────────────────────────────────────────────
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"')

    # ── Enum types ───────────────────────────────────────────────────────
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE consent_purpose AS ENUM (
                'resume_storage','job_matching','auto_apply',
                'whatsapp_alerts','email_tracking','linkedin_import',
                'referral_activation','analytics'
            );
        EXCEPTION WHEN duplicate_object THEN NULL; END $$
    """)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE application_status AS ENUM (
                'queued','tailoring','applying','applied','viewed',
                'replied','screening','interview','offer','rejected',
                'withdrawn','failed'
            );
        EXCEPTION WHEN duplicate_object THEN NULL; END $$
    """)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE referral_status AS ENUM (
                'drafted','sent','responded','expired'
            );
        EXCEPTION WHEN duplicate_object THEN NULL; END $$
    """)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE subscription_plan AS ENUM (
                'free','starter','pro','power'
            );
        EXCEPTION WHEN duplicate_object THEN NULL; END $$
    """)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE job_source AS ENUM (
                'naukri','linkedin','iimjobs','foundit',
                'instahire','direct_career_page','indeed_india'
            );
        EXCEPTION WHEN duplicate_object THEN NULL; END $$
    """)

    # ── candidates ───────────────────────────────────────────────────────
    op.create_table("candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("supabase_uid", sa.String(255), nullable=False),
        sa.Column("email_encrypted", sa.Text, nullable=False),
        sa.Column("phone_encrypted", sa.Text, nullable=True),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("state", sa.String(100), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("is_paused", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("plan", sa.String(50), nullable=False, server_default="free"),
        sa.Column("data_deletion_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_candidates_supabase_uid", "candidates", ["supabase_uid"], unique=True)
    op.create_index("ix_candidates_active", "candidates", ["is_active", "is_paused"])

    # ── candidate_profiles ───────────────────────────────────────────────
    op.create_table("candidate_profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("resume_s3_key", sa.String(500), nullable=True),
        sa.Column("resume_text_encrypted", sa.Text, nullable=True),
        sa.Column("resume_parsed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("total_experience_years", sa.Float, nullable=True),
        sa.Column("current_title", sa.String(200), nullable=True),
        sa.Column("current_company", sa.String(200), nullable=True),
        sa.Column("current_salary_lpa", sa.Float, nullable=True),
        sa.Column("expected_salary_min_lpa", sa.Float, nullable=True),
        sa.Column("expected_salary_max_lpa", sa.Float, nullable=True),
        sa.Column("education", postgresql.JSON, nullable=True),
        sa.Column("skills", postgresql.ARRAY(sa.String), nullable=True),
        sa.Column("certifications", postgresql.ARRAY(sa.String), nullable=True),
        sa.Column("resume_vector", pgvector.sqlalchemy.Vector(1536), nullable=True),
        sa.Column("has_premier_institute", sa.Boolean, server_default="false"),
        sa.Column("notice_period_days", sa.Integer, nullable=True),
        sa.Column("work_mode_preference", sa.String(50), nullable=True),
        sa.Column("voice_profile", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_candidate_profiles_candidate_id", "candidate_profiles", ["candidate_id"], unique=True)

    # HNSW index for candidate vectors — ANN search for match engine
    op.execute("""
        CREATE INDEX ix_candidate_profiles_vector_hnsw
        ON candidate_profiles
        USING hnsw (resume_vector vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)

    # ── candidate_preferences ────────────────────────────────────────────
    op.create_table("candidate_preferences",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("preferred_cities", postgresql.ARRAY(sa.String), nullable=True),
        sa.Column("open_to_relocation", sa.Boolean, server_default="false"),
        sa.Column("target_titles", postgresql.ARRAY(sa.String), nullable=True),
        sa.Column("target_industries", postgresql.ARRAY(sa.String), nullable=True),
        sa.Column("target_companies", postgresql.ARRAY(sa.String), nullable=True),
        sa.Column("blacklisted_companies", postgresql.ARRAY(sa.String), nullable=True),
        sa.Column("min_salary_lpa", sa.Float, nullable=True),
        sa.Column("work_modes", postgresql.ARRAY(sa.String), nullable=True),
        sa.Column("auto_apply_enabled", sa.Boolean, server_default="false"),
        sa.Column("min_match_score_to_alert", sa.Float, server_default="0.70"),
        sa.Column("min_match_score_to_auto_apply", sa.Float, server_default="0.80"),
        sa.Column("max_applications_per_day", sa.Integer, server_default="20"),
        sa.Column("apply_mode", sa.String(50), server_default="approve_first"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_candidate_preferences_candidate_id", "candidate_preferences", ["candidate_id"], unique=True)

    # ── consent_records ──────────────────────────────────────────────────
    op.create_table("consent_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purpose", sa.Text, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False),
        sa.Column("consent_version", sa.String(20), nullable=False),
        sa.Column("ip_address", postgresql.INET, nullable=True),
        sa.Column("user_agent", sa.Text, nullable=True),
        sa.Column("channel", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_consent_candidate_purpose", "consent_records", ["candidate_id", "purpose"])
    op.create_index("ix_consent_active", "consent_records", ["candidate_id", "purpose", "is_active"])

    # ── job_postings ─────────────────────────────────────────────────────
    op.create_table("job_postings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("external_job_id", sa.String(500), nullable=False),
        sa.Column("dedup_hash", sa.String(64), nullable=False),
        sa.Column("apply_url", sa.Text, nullable=False),
        sa.Column("portal_apply_type", sa.String(50), nullable=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("company_name", sa.String(500), nullable=False),
        sa.Column("company_domain", sa.String(200), nullable=True),
        sa.Column("location_city", sa.String(200), nullable=True),
        sa.Column("location_state", sa.String(200), nullable=True),
        sa.Column("work_mode", sa.String(50), nullable=True),
        sa.Column("salary_min_lpa", sa.Float, nullable=True),
        sa.Column("salary_max_lpa", sa.Float, nullable=True),
        sa.Column("salary_display", sa.String(200), nullable=True),
        sa.Column("experience_min_years", sa.Float, nullable=True),
        sa.Column("experience_max_years", sa.Float, nullable=True),
        sa.Column("required_skills", postgresql.ARRAY(sa.String), nullable=True),
        sa.Column("industries", postgresql.ARRAY(sa.String), nullable=True),
        sa.Column("jd_text", sa.Text, nullable=True),
        sa.Column("jd_keywords", postgresql.ARRAY(sa.String), nullable=True),
        sa.Column("open_text_questions", postgresql.JSON, nullable=True),
        sa.Column("jd_vector", pgvector.sqlalchemy.Vector(1536), nullable=True),
        sa.Column("is_active", sa.Boolean, server_default="true"),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("detected_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_unique_constraint("uq_job_source_external_id", "job_postings", ["source", "external_job_id"])
    op.create_index("ix_job_postings_dedup_hash", "job_postings", ["dedup_hash"])
    op.create_index("ix_job_postings_active_detected", "job_postings", ["is_active", "detected_at"])
    op.create_index("ix_job_postings_company", "job_postings", ["company_name"])
    op.create_index("ix_job_postings_source", "job_postings", ["source"])

    # HNSW index for JD vectors — ANN search per new posting
    op.execute("""
        CREATE INDEX ix_job_postings_vector_hnsw
        ON job_postings
        USING hnsw (jd_vector vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)

    # ── applications ─────────────────────────────────────────────────────
    op.create_table("applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("job_postings.id"), nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="queued"),
        sa.Column("match_score", sa.Float, nullable=True),
        sa.Column("tailored_resume_s3_key", sa.String(500), nullable=True),
        sa.Column("cover_letter_text", sa.Text, nullable=True),
        sa.Column("open_text_answers", postgresql.JSON, nullable=True),
        sa.Column("apply_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("apply_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("portal_confirmation_id", sa.String(500), nullable=True),
        sa.Column("apply_worker_id", sa.String(200), nullable=True),
        sa.Column("retry_count", sa.Integer, server_default="0"),
        sa.Column("error_detail", sa.Text, nullable=True),
        sa.Column("recruiter_reply_detected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recruiter_reply_sentiment", sa.String(50), nullable=True),
        sa.Column("recruiter_email_subject", sa.Text, nullable=True),
        sa.Column("alert_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("receipt_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_unique_constraint("uq_application_candidate_job", "applications", ["candidate_id", "job_id"])
    op.create_index("ix_applications_candidate_status", "applications", ["candidate_id", "status"])
    op.create_index("ix_applications_status_created", "applications", ["status", "created_at"])
    op.create_index("ix_applications_candidate_created", "applications", ["candidate_id", "created_at"])

    # ── application_receipts ─────────────────────────────────────────────
    op.create_table("application_receipts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("application_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("fields_submitted", postgresql.JSON, nullable=True),
        sa.Column("files_attached", postgresql.JSON, nullable=True),
        sa.Column("portal_response_raw", sa.Text, nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_application_receipts_application_id", "application_receipts", ["application_id"], unique=True)

    # ── match_scores ─────────────────────────────────────────────────────
    op.create_table("match_scores",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("job_postings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vector_score", sa.Float, nullable=False),
        sa.Column("final_score", sa.Float, nullable=False),
        sa.Column("score_breakdown", postgresql.JSON, nullable=True),
        sa.Column("candidate_action", sa.String(50), nullable=True),
        sa.Column("alert_sent", sa.Boolean, server_default="false"),
        sa.Column("alerted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("action_taken_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_unique_constraint("uq_match_candidate_job", "match_scores", ["candidate_id", "job_id"])
    op.create_index("ix_match_scores_candidate_score", "match_scores", ["candidate_id", "final_score"])
    op.create_index("ix_match_scores_alert_pending", "match_scores", ["alert_sent", "final_score"])

    # ── whatsapp_sessions ────────────────────────────────────────────────
    op.create_table("whatsapp_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("wa_phone_number", sa.String(20), nullable=False),
        sa.Column("pending_action", sa.String(100), nullable=True),
        sa.Column("pending_context", postgresql.JSON, nullable=True),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("window_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_wa_sessions_candidate", "whatsapp_sessions", ["candidate_id"])
    op.create_index("ix_wa_sessions_phone", "whatsapp_sessions", ["wa_phone_number"])

    # ── referral_requests ────────────────────────────────────────────────
    op.create_table("referral_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("job_postings.id"), nullable=False),
        sa.Column("connection_linkedin_id", sa.String(200), nullable=True),
        sa.Column("connection_name", sa.String(200), nullable=True),
        sa.Column("connection_title", sa.String(300), nullable=True),
        sa.Column("connection_company", sa.String(300), nullable=True),
        sa.Column("connection_strength_score", sa.String(20), nullable=True),
        sa.Column("drafted_message", sa.Text, nullable=True),
        sa.Column("channel", sa.String(50), nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default="drafted"),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminder_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_referral_candidate_job", "referral_requests", ["candidate_id", "job_id"])
    op.create_index("ix_referral_status", "referral_requests", ["status", "created_at"])

    # ── subscriptions ────────────────────────────────────────────────────
    op.create_table("subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("candidate_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plan", sa.Text, nullable=False, server_default="free"),
        sa.Column("is_active", sa.Boolean, server_default="true"),
        sa.Column("razorpay_subscription_id", sa.String(200), nullable=True),
        sa.Column("razorpay_customer_id", sa.String(200), nullable=True),
        sa.Column("applications_used_this_month", sa.Integer, server_default="0"),
        sa.Column("usage_reset_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_subscriptions_candidate_id", "subscriptions", ["candidate_id"], unique=True)
    op.create_index("ix_subscriptions_plan_active", "subscriptions", ["plan", "is_active"])
    op.create_index("ix_subscriptions_razorpay", "subscriptions", ["razorpay_subscription_id"])

    # ── DPDP retention trigger ───────────────────────────────────────────
    # Auto-flag inactive candidates for purge after 90 days
    op.execute("""
        CREATE OR REPLACE FUNCTION flag_inactive_candidates_for_deletion()
        RETURNS void LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE candidates
            SET data_deletion_requested_at = NOW()
            WHERE is_active = true
              AND data_deletion_requested_at IS NULL
              AND last_active_at < NOW() - INTERVAL '90 days';
        END;
        $$;
    """)


def downgrade() -> None:
    for table in [
        "subscriptions", "referral_requests", "whatsapp_sessions",
        "match_scores", "application_receipts", "applications",
        "job_postings", "consent_records", "candidate_preferences",
        "candidate_profiles", "candidates",
    ]:
        op.drop_table(table)

    for enum_type in [
        "consent_purpose", "application_status", "referral_status",
        "subscription_plan", "job_source",
    ]:
        op.execute(f"DROP TYPE IF EXISTS {enum_type}")
