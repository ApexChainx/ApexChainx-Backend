from celery import Celery
from celery.signals import worker_process_shutdown

from app.core.config import settings

celery_app = Celery(
    "apexchainx",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.tasks.auth_tasks",
        "app.tasks.block_poller_tasks",
        "app.tasks.outage_tasks",
        "app.tasks.audit_tasks",
        "app.tasks.oauth_tasks",
        "app.tasks.sla_tasks",
        # #710: TxIndexer ingest pass. Not on the beat schedule: a deployment
        # runs it from its own scheduler with the cursor it last persisted.
        "app.tasks.tx_indexer_tasks",
        # #566: imported (only) by workers so its ``worker_ready`` handler is
        # registered before the signal fires; web/beat imports never load it.
        "app.tasks.sla_cache_warmup_bootstrap",
        "app.tasks.webhook_secret_housekeeping",
        "app.tasks.webhook_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    task_always_eager=settings.CELERY_TASK_ALWAYS_EAGER,
    task_store_eager_result=True,
    worker_prefetch_multiplier=1,
    result_expires=86400,  # 24 hours
    beat_schedule={
        "retry-pending-webhook-deliveries": {
            "task": "app.tasks.webhook_tasks.retry_pending_webhook_deliveries",
            "schedule": 60.0,  # every 60 seconds
        },
        "cleanup-expired-auth-rows": {
            "task": "app.tasks.auth_tasks.cleanup_expired_auth_rows",
            "schedule": 3600.0,  # every hour
        },
        # #568: sweep OAuth connect-state rows that outlived their expires_at.
        "prune-expired-oauth-states": {
            "task": "app.tasks.oauth_tasks.prune_expired_oauth_states",
            "schedule": 3600.0,  # every hour
        },
        "expire-old-webhook-secrets": {
            "task": "app.tasks.webhook_secret_housekeeping.expire_old_secrets",
            "schedule": 86400.0,  # every day
        },
        "cleanup-old-outage-events": {
            "task": "app.tasks.outage_tasks.cleanup_old_outage_events",
            "schedule": 86400.0,  # every day
        },
        "archive-old-audit-entries": {
            "task": "app.tasks.audit_tasks.archive_old_audit_entries",
            "schedule": 86400.0,  # every day
        },
        # #566: keep the top-N SLA cache entries warm so reads after a restart
        # (or mid-day eviction) hit Redis instead of recomputing.
        "warm-sla-cache": {
            "task": "app.tasks.sla_tasks.warm_sla_cache_task",
            "schedule": 86400.0,  # every day
        },
        # #722-#726: tail Horizon ledgers to confirm pending payments.
        "poll-stellar-blocks": {
            "task": "app.tasks.block_poller_tasks.poll_stellar_blocks",
            "schedule": float(settings.BLOCK_POLLER_INTERVAL_SECONDS),
        },
    },
)


@worker_process_shutdown.connect
def _dispose_db_connections(**_kwargs) -> None:
    """Close pooled connections when a worker process exits."""
    from app.db.session import audit_engine, engine

    engine.dispose()
    audit_engine.dispose()
