"""Convert applications.status, subscriptions.plan, referral_requests.status
from text to their proper Postgres enum types

Revision ID: 0004
Revises: 0003
Create Date: 2026-08-13
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    # applications.status — default must be dropped before type change,
    # then re-added with the correct enum cast
    op.execute("ALTER TABLE applications ALTER COLUMN status DROP DEFAULT")
    op.execute(
        "ALTER TABLE applications "
        "ALTER COLUMN status TYPE application_status "
        "USING status::application_status"
    )
    op.execute("ALTER TABLE applications ALTER COLUMN status SET DEFAULT 'queued'::application_status")

    # subscriptions.plan
    op.execute("ALTER TABLE subscriptions ALTER COLUMN plan DROP DEFAULT")
    op.execute(
        "ALTER TABLE subscriptions "
        "ALTER COLUMN plan TYPE subscription_plan "
        "USING plan::subscription_plan"
    )
    op.execute("ALTER TABLE subscriptions ALTER COLUMN plan SET DEFAULT 'free'::subscription_plan")

    # referral_requests.status
    op.execute("ALTER TABLE referral_requests ALTER COLUMN status DROP DEFAULT")
    op.execute(
        "ALTER TABLE referral_requests "
        "ALTER COLUMN status TYPE referral_status "
        "USING status::referral_status"
    )
    op.execute("ALTER TABLE referral_requests ALTER COLUMN status SET DEFAULT 'drafted'::referral_status")


def downgrade():
    op.execute("ALTER TABLE applications ALTER COLUMN status DROP DEFAULT")
    op.execute("ALTER TABLE applications ALTER COLUMN status TYPE text USING status::text")
    op.execute("ALTER TABLE applications ALTER COLUMN status SET DEFAULT 'queued'::text")

    op.execute("ALTER TABLE subscriptions ALTER COLUMN plan DROP DEFAULT")
    op.execute("ALTER TABLE subscriptions ALTER COLUMN plan TYPE text USING plan::text")
    op.execute("ALTER TABLE subscriptions ALTER COLUMN plan SET DEFAULT 'free'::text")

    op.execute("ALTER TABLE referral_requests ALTER COLUMN status DROP DEFAULT")
    op.execute("ALTER TABLE referral_requests ALTER COLUMN status TYPE text USING status::text")
    op.execute("ALTER TABLE referral_requests ALTER COLUMN status SET DEFAULT 'drafted'::text")
