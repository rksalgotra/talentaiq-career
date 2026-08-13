from celery import Celery
from celery.schedules import crontab
from app.core.config import settings

celery_app = Celery(
    "talentaiq_career",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.workers.tasks.watch",
        "app.workers.tasks.match",
        "app.workers.tasks.tailor",
        "app.workers.tasks.apply",
        "app.workers.tasks.notify",
        "app.workers.tasks.maintenance",
    ],
)

celery_app.conf.update(
    # ── Serialisation ────────────────────────────────────────────────
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Kolkata",
    enable_utc=True,

    # ── Queue routing ─────────────────────────────────────────────────
    task_routes={
        "app.workers.tasks.watch.*":       {"queue": "watch_queue"},
        "app.workers.tasks.match.*":       {"queue": "match_queue"},
        "app.workers.tasks.tailor.*":      {"queue": "tailor_queue"},
        "app.workers.tasks.apply.*":       {"queue": "apply_queue"},
        "app.workers.tasks.notify.*":      {"queue": "match_queue"},
        "app.workers.tasks.maintenance.*": {"queue": "watch_queue"},
    },

    # ── Priority queues (higher = more important) ─────────────────────
    task_queue_max_priority=10,
    task_default_priority=5,

    # ── Retry defaults ────────────────────────────────────────────────
    task_max_retries=3,
    task_default_retry_delay=60,        # seconds

    # ── Worker concurrency ────────────────────────────────────────────
    worker_prefetch_multiplier=1,       # one task at a time per worker slot
    task_acks_late=True,                # ack only after task completes
    task_reject_on_worker_lost=True,    # re-queue if worker dies mid-task

    # ── Result expiry ─────────────────────────────────────────────────
    result_expires=3600,                # 1 hour

    # ── Beat schedule — periodic tasks ───────────────────────────────
    beat_schedule={
        # Watch: poll Naukri every 5 minutes
        # PAUSED: watch-naukri and watch-linkedin disabled until Playwright
        # is installed and Oxylabs proxy credentials are configured. Both
        # were retrying every 2 minutes with ModuleNotFoundError otherwise.
        # "watch-naukri": {
        #     "task": "app.workers.tasks.watch.watch_portal",
        #     "schedule": 300,
        #     "args": ["naukri"],
        #     "options": {"queue": "watch_queue", "priority": 3},
        # },
        # "watch-linkedin": {
        #     "task": "app.workers.tasks.watch.watch_portal",
        #     "schedule": 300,
        #     "args": ["linkedin"],
        #     "options": {"queue": "watch_queue", "priority": 3},
        # },
        # Alert: send pending WhatsApp match alerts every 2 minutes
        "send-match-alerts": {
            "task": "app.workers.tasks.notify.send_pending_alerts",
            "schedule": 120,            # 2 minutes
            "options": {"queue": "match_queue", "priority": 7},
        },
        # Maintenance: DPDP retention purge — daily at 2am IST
        "dpdp-retention-purge": {
            "task": "app.workers.tasks.maintenance.run_retention_purge",
            "schedule": crontab(hour=2, minute=0),
            "options": {"queue": "watch_queue"},
        },
        # Maintenance: reset monthly usage counters — 1st of month, midnight IST
        "reset-monthly-usage": {
            "task": "app.workers.tasks.maintenance.reset_monthly_usage",
            "schedule": crontab(hour=0, minute=0, day_of_month=1),
            "options": {"queue": "watch_queue"},
        },
        # Maintenance: expire stale job postings — daily at 3am IST
        "expire-stale-jobs": {
            "task": "app.workers.tasks.maintenance.expire_stale_jobs",
            "schedule": crontab(hour=3, minute=0),
            "options": {"queue": "watch_queue"},
        },
    },
)
