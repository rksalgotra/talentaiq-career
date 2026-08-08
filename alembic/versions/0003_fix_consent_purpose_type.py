"""Convert consent_records.purpose from text to consent_purpose enum type

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-08
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE consent_records "
        "ALTER COLUMN purpose TYPE consent_purpose "
        "USING purpose::consent_purpose"
    )


def downgrade():
    op.execute(
        "ALTER TABLE consent_records "
        "ALTER COLUMN purpose TYPE text "
        "USING purpose::text"
    )
