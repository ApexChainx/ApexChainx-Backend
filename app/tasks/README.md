# Background tasks

## Starting the processes

Redis must be reachable at `CELERY_BROKER_URL`, and `CELERY_TASK_ALWAYS_EAGER` must be `false`.

```bash
celery -A app.tasks.celery_app worker --loglevel=info
celery -A app.tasks.celery_app beat --loglevel=info   # run exactly one beat
```

With `CELERY_TASK_ALWAYS_EAGER=true` (allowed only when `ENVIRONMENT` is `local` or `test`) tasks run inline,
without real retry or backoff.

## Beat schedule (`celery_app.py`)

| Task | Every |
|------|-------|
| `webhook_tasks.retry_pending_webhook_deliveries` | 60 s |
| `block_poller_tasks.poll_stellar_blocks` | `BLOCK_POLLER_INTERVAL_SECONDS` (does nothing unless `BLOCK_POLLER_ENABLED`) |
| `auth_tasks.cleanup_expired_auth_rows` | 1 h |
| `oauth_tasks.prune_expired_oauth_states` | 1 h |
| `webhook_secret_housekeeping.expire_old_secrets` | 24 h |
| `outage_tasks.cleanup_old_outage_events` | 24 h |
| `audit_tasks.archive_old_audit_entries` | 24 h |
| `sla_tasks.warm_sla_cache_task` | 24 h |

`tx_indexer_tasks.index_transactions` is not scheduled; see `docs/TX_INDEXER.md`.

## Retry semantics

`task_acks_late=True` and `worker_prefetch_multiplier=1`: a task lost with its worker is redelivered,
so tasks should be safe to run twice. Results expire after 24 hours.

| Task | Task-level retries | Default delay |
|------|--------------------|---------------|
| `dispatch_webhook_delivery` | 5 | 30 s |
| `trigger_sla_violation_async` | 3 | 15 s |

Task retries cover unexpected errors while running the task. A receiver that answers with an error is handled
separately, through the delivery's `next_retry_at` and the 60 second sweep
(see `app/services/webhook_service.py`). For the SLA tasks, check the decorators in `sla_tasks.py`.
