"""Change embedding vector dimension from 1536 to 384 (local sentence-transformers)

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-04
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("DROP INDEX IF EXISTS ix_candidate_profiles_vector_hnsw")
    op.execute("DROP INDEX IF EXISTS ix_job_postings_vector_hnsw")

    op.execute("UPDATE candidate_profiles SET resume_vector = NULL")
    op.execute("UPDATE job_postings SET jd_vector = NULL")

    op.execute("ALTER TABLE candidate_profiles ALTER COLUMN resume_vector TYPE vector(384)")
    op.execute("ALTER TABLE job_postings ALTER COLUMN jd_vector TYPE vector(384)")

    op.execute(
        "CREATE INDEX ix_candidate_profiles_vector_hnsw "
        "ON candidate_profiles USING hnsw (resume_vector vector_cosine_ops)"
    )
    op.execute(
        "CREATE INDEX ix_job_postings_vector_hnsw "
        "ON job_postings USING hnsw (jd_vector vector_cosine_ops)"
    )


def downgrade():
    op.execute("DROP INDEX IF EXISTS ix_candidate_profiles_vector_hnsw")
    op.execute("DROP INDEX IF EXISTS ix_job_postings_vector_hnsw")

    op.execute("UPDATE candidate_profiles SET resume_vector = NULL")
    op.execute("UPDATE job_postings SET jd_vector = NULL")

    op.execute("ALTER TABLE candidate_profiles ALTER COLUMN resume_vector TYPE vector(1536)")
    op.execute("ALTER TABLE job_postings ALTER COLUMN jd_vector TYPE vector(1536)")

    op.execute(
        "CREATE INDEX ix_candidate_profiles_vector_hnsw "
        "ON candidate_profiles USING hnsw (resume_vector vector_cosine_ops)"
    )
    op.execute(
        "CREATE INDEX ix_job_postings_vector_hnsw "
        "ON job_postings USING hnsw (jd_vector vector_cosine_ops)"
    )
