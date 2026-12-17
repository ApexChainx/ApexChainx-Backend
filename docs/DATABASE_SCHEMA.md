# Database schema overview

Summary of the core tables as declared by the SQLAlchemy models. Migrations in `alembic/versions/` are the
source of truth for indexes and constraints.

```mermaid
erDiagram
    outages ||--o{ outage_events : "has (cascade delete)"
    outages ||--o{ sla_results : "has (delete restricted)"
    outages |o--o{ payment_transactions : "settles (set null)"
    sla_results |o--o| payment_transactions : "one payment per result"
    sla_results ||--o{ sla_disputes : "disputed"
    sla_disputes ||--o{ dispute_audit_logs : "history"
    webhooks ||--o{ webhook_deliveries : "sends (cascade delete)"
    users ||--o{ sessions : "has"
    users ||--o{ token_families : "has"
```

| Domain | Table | Key columns |
|--------|-------|-------------|
| Outages | `outages` | `id`, `site_id`, `severity`, `status`, `detected_at`, `resolved_at`, `mttr_minutes` |
| | `outage_events` | `outage_id`, `event_type`, `detail`, `occurred_at` |
| SLA | `sla_results` | `outage_id`, `status`, `amount`, `payment_type`, `policy_version`, `is_latest` |
| | `sla_config_history` | `severity`, `policy_version`, thresholds, `publish_token` |
| | `sla_analytics_snapshots` | `snapshot_key`, totals, `checksum` |
| | `sla_disputes`, `dispute_audit_logs` | `sla_result_id`, `status`, reason and resolution |
| Payments | `payment_transactions` | `transaction_hash` (unique), `amount`, `status`, `sla_result_id` (unique), `retry_count` |
| | `wallets` | `user_id` (unique), `public_key` (unique) |
| Webhooks | `webhooks` | `url`, encrypted `secret`, `events`, `deleted_at` |
| | `webhook_deliveries` | `event`, `payload`, `status`, `attempt_count`, `next_retry_at` |
| Audit | `audit_logs` | `event_type`, `actor_id`, `correlation_id`, `prev_hash`, `entry_hash` |
| Auth and jobs | `users`, `sessions`, `token_families`, `auth_attempt_ledger`, `api_keys`, `jobs` | |

`audit_logs` has no foreign keys. `prev_hash` and `entry_hash` chain the entries; check the chain with
`GET /api/v1/audit/verify` (admin).

To inspect a local database:

```bash
alembic current
psql "$DATABASE_URL" -c '\d+ payment_transactions'
```
