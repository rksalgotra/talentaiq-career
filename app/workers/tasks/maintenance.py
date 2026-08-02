"""
Maintenance worker — scheduled via Celery beat.
Handles DPDP data retention, monthly usage resets, and stale job cleanup.
"""
from celery.utils.log import get_task_logger
from app.workers.celery_app import celery_app
from app.workers.db import get_sync_db

logger = get_task_logger(__name__)


@celery_app.task(
    name="app.workers.tasks.maintenance.run_retention_purge",
    queue="watch_queue",
)
def run_retention_purge():
    """
    DPDP 2023 — Data retention enforcement.
    Runs daily at 2am IST.

    Two operations:
    1. Flag candidates inactive > 90 days for deletion
    2. Hard-delete candidates flagged > 30 days ago
       (consent_records retained — legal obligation)
    """
    from sqlalchemy import text
    from datetime import datetime, timezone

    logger.info("retention_purge_start")

    with get_sync_db() as db:
        # Step 1: Flag inactive candidates (>90 days no activity)
        flag_result = db.execute(text("""
            UPDATE candidates
            SET data_deletion_requested_at = NOW()
            WHERE is_active = true
              AND data_deletion_requested_at IS NULL
              AND (last_active_at < NOW() - INTERVAL '90 days'
                   OR (last_active_at IS NULL AND created_at < NOW() - INTERVAL '90 days'))
        """))
        flagged = flag_result.rowcount

        # Step 2: Hard delete candidates flagged > 30 days ago
        # Cascades to: profiles, preferences, applications, receipts,
        #              matches, sessions, referrals, subscriptions
        # Does NOT cascade to consent_records (DPDP legal obligation)
        delete_result = db.execute(text("""
            DELETE FROM candidates
            WHERE data_deletion_requested_at IS NOT NULL
              AND data_deletion_requested_at < NOW() - INTERVAL '30 days'
              AND is_active = false
        """))
        deleted = delete_result.rowcount
        db.commit()

    logger.info(
        "retention_purge_complete",
        flagged_for_deletion=flagged,
        hard_deleted=deleted,
    )
    return {"flagged": flagged, "deleted": deleted}


@celery_app.task(
    name="app.workers.tasks.maintenance.reset_monthly_usage",
    queue="watch_queue",
)
def reset_monthly_usage():
    """
    Reset monthly application usage counters on the 1st of each month.
    Runs at midnight IST on the 1st.
    """
    from sqlalchemy import text
    from datetime import datetime, timezone

    logger.info("reset_monthly_usage_start")

    with get_sync_db() as db:
        result = db.execute(text("""
            UPDATE subscriptions
            SET applications_used_this_month = 0,
                usage_reset_at = NOW()
            WHERE is_active = true
        """))
        db.commit()
        reset_count = result.rowcount

    logger.info("reset_monthly_usage_complete", reset=reset_count)
    return {"reset": reset_count}


@celery_app.task(
    name="app.workers.tasks.maintenance.expire_stale_jobs",
    queue="watch_queue",
)
def expire_stale_jobs():
    """
    Mark job postings older than 30 days as inactive.
    Prevents the match engine from alerting candidates to stale roles.
    Runs daily at 3am IST.
    """
    from sqlalchemy import text

    logger.info("expire_stale_jobs_start")

    with get_sync_db() as db:
        result = db.execute(text("""
            UPDATE job_postings
            SET is_active = false
            WHERE is_active = true
              AND detected_at < NOW() - INTERVAL '30 days'
        """))
        db.commit()
        expired = result.rowcount

    logger.info("expire_stale_jobs_complete", expired=expired)
    return {"expired": expired}
