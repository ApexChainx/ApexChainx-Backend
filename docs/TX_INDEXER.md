# TxIndexer

`TxIndexer` keeps the `payment_transactions` table in step with the Stellar
chain. It reads the Horizon payment stream one bounded page at a time, maps
each record onto the ledger row shape, and inserts it idempotently.

| Piece | Location |
| --- | --- |
| Fetch, retry policy, parsing, `run_once` | `app/services/tx_indexer.py` |
| Idempotent insert | `app/repositories/tx_indexer_repository.py` |
| Configuration | `app/core/config.py`, `.env.example` §15 |

## Ingest contract

```
Horizon /payments --fetch (retry)--> FetchedPage --parse--> IndexedTransaction[] --upsert--> payment_transactions
```

* **One page per pass.** `run_once(cursor)` fetches at most
  `TX_INDEXER_BATCH_SIZE` records and returns
  `IndexResult(fetched, inserted, next_cursor)`. The caller owns the cursor and
  is expected to persist `next_cursor` only after `run_once` returns: the
  ingest is at-least-once, not at-most-once.
* **Idempotent.** The insert is a single PostgreSQL
  `INSERT ... ON CONFLICT (transaction_hash) DO NOTHING`, so a re-delivered
  batch (retry, replay, overlapping runs) inserts zero rows rather than
  raising or duplicating a payment. `IndexResult.inserted` reports the rows
  that were actually new.
* **Strict parsing.** Amounts are converted from Horizon's decimal strings to
  exact stroops (7 decimal places) and timestamps are normalized to
  timezone-aware UTC. A record without a `transaction_hash` cannot take part
  in conflict resolution, so it fails the batch (`TxIndexerError`) instead of
  being stored.
* Indexed rows are prefixed `txidx_` and carry `status="confirmed"`, which
  keeps them distinguishable from settlement rows minted by
  `PaymentRepository` (`pay_...`).

## Retry with backoff (#713)

Horizon answers `429`/`5xx` and drops connections during ordinary operation. A
single blip used to abort the pass, leaving the cursor stalled and every later
payment unindexed. `RetryPolicy` now wraps the fetch:

| Attempt | Delay (defaults, before jitter) |
| --- | --- |
| 1 | immediate |
| 2 | 0.5 s |
| 3 | 1.0 s |
| 4 | 2.0 s |
| 5+ | 4.0 s, 8.0 s, capped at `TX_INDEXER_BACKOFF_MAX_SECONDS` |

* **What is retried:** `httpx` timeout/transport errors and HTTP
  `408, 425, 429, 500, 502, 503, 504`. Everything else — notably a `400` from a
  malformed cursor — fails on the first attempt because it would fail
  identically on every retry.
* **Jitter:** each delay is scaled by a uniform factor in
  `[1 - TX_INDEXER_BACKOFF_JITTER_RATIO, 1 + TX_INDEXER_BACKOFF_JITTER_RATIO]`
  and clamped to the max delay, so a fleet of workers does not retry in
  lockstep against a recovering Horizon.
* **Bounded:** retries are capped by attempt count (`TX_INDEXER_MAX_ATTEMPTS`),
  not elapsed time. Exhaustion raises `TxIndexerRetryExhausted` chained from
  the last transport error; the caller decides whether to log, alert or
  re-schedule.
* Every failed attempt logs the structured event `tx_indexer_retry` with the
  attempt number, delay and error; exhaustion logs
  `tx_indexer_retry_exhausted`.

### Configuration

| Setting | Default | Meaning |
| --- | --- | --- |
| `TX_INDEXER_BATCH_SIZE` | `50` | Payments per page (Horizon caps at 200). |
| `TX_INDEXER_MAX_ATTEMPTS` | `4` | Total attempts per fetch, first try included. |
| `TX_INDEXER_BACKOFF_BASE_SECONDS` | `0.5` | Delay before the first retry. |
| `TX_INDEXER_BACKOFF_MAX_SECONDS` | `8.0` | Ceiling for a single backoff. |
| `TX_INDEXER_BACKOFF_JITTER_RATIO` | `0.5` | ± fraction applied to each delay. |
| `TX_INDEXER_TIMEOUT_SECONDS` | `10.0` | Horizon HTTP timeout. |

Out-of-range values are rejected at startup by `validate_critical_settings`,
so a typo cannot silently turn the indexer into a tight retry loop.

## Operating notes

* Cursor storage is the runner's responsibility. Persist `next_cursor` after a
  successful `run_once`; on `TxIndexerRetryExhausted`, leave the cursor where it
  is and let the next scheduled pass re-fetch the same page — the upsert makes
  the overlap free.
* The retry budget bounds one page, not the whole stream; a sustained Horizon
  outage surfaces as repeated `tx_indexer_retry_exhausted` events rather than a
  hung worker.
* `HorizonPaymentSource` reads `STELLAR_HORIZON_URL` from the environment (see
  `docs/STELLAR_INTEGRATION.md`) and is inert unless the indexer is scheduled.

## Troubleshooting

The Celery task `app.tasks.tx_indexer_tasks.index_transactions` runs one pass from the cursor you give it.
It is **not** on the beat schedule, so nothing is indexed until something invokes it. It reads
`TX_INDEXER_HORIZON_URL` and returns `fetched`, `stored`, `skipped` and `cursor`.

### Missed payments

1. Check the probe: `curl -s http://localhost:8000/api/v1/indexer/health`. `degraded` with `no_successful_run`
   usually means the task was never scheduled.
2. Check that your scheduler saves the returned `cursor` and passes it to the next pass. With no cursor,
   each pass starts from the default start of the Horizon stream.
3. A pass reads one page. Run further passes until `fetched` is 0 to catch up.

### Replaying a range

Run a pass with an older `paging_token` as the cursor:

```bash
celery -A app.tasks.celery_app call app.tasks.tx_indexer_tasks.index_transactions --args='["<paging_token>"]'
```

This needs a running worker and `CELERY_TASK_ALWAYS_EAGER=false`. Keep passing the returned `cursor` until you
reach the point you had already indexed.

### Why replay is safe

Rows are inserted with `ON CONFLICT (transaction_hash) DO NOTHING`, so re-reading a page does not duplicate
payments. It also does not update a row that already exists: replay fills gaps, it does not repair bad rows.

## Health probe (#714)

`GET /api/v1/indexer/health` reports whether the stream is actually being
indexed. The ingest loop runs in a worker process and the probe is served by
the API process, so the worker publishes a heartbeat to Redis
(`tx_indexer:state`, TTL `TX_INDEXER_STATE_TTL_SECONDS`) after every pass, and
the probe reads it back alongside a `SELECT 1` against the ledger database.

```json
{
  "status": "ok",
  "reason": null,
  "observed_at": "2026-10-20T12:00:00+00:00",
  "last_attempt_at": "2026-10-20T11:59:50+00:00",
  "last_success_at": "2026-10-20T11:59:50+00:00",
  "lag_seconds": 10.0,
  "max_lag_seconds": 120,
  "consecutive_failures": 0,
  "last_error": null,
  "last_inserted": 42,
  "components": {
    "database": {"status": "ok", "details": {}},
    "state_store": {"status": "ok", "details": {}}
  }
}
```

| Status | HTTP | When |
| --- | --- | --- |
| `ok` | 200 | A successful pass within `TX_INDEXER_HEALTH_MAX_LAG_SECONDS`. |
| `degraded` | 200 | No successful pass recorded, the last pass failed, or the heartbeat is stale (`reason` names which). |
| `down` | 503 | The ledger database is unreachable, so no write can land. |

Precedence is deliberate: a database outage outranks indexer state, `degraded`
never returns 503 (a fresh deployment or one failed pass must not drain the API
from the load balancer), and a Redis failure is fail-open — an unreadable
heartbeat reports `no_successful_run`, never `down`. The response is
unauthenticated, like `/health/readiness`; `last_error` is truncated to 240
characters.

### Lag monitoring and alerts

The default acceptable lag is **120 seconds**, configured by
`TX_INDEXER_HEALTH_MAX_LAG_SECONDS`. Treat `lag_seconds` as the age of the
last successful indexer pass, not as the difference between the latest Stellar
ledger and the persisted cursor. A fresh successful pass can therefore report
low lag while still being behind the chain; use the cursor and pass results
when diagnosing backlog.

The health endpoint reports the signals below. Alert routing and evaluation
belong to the deployment's monitoring system; the endpoint does not emit
alerts itself.

| Signal | Recommended response |
| --- | --- |
| `status=ok`, `lag_seconds <= max_lag_seconds` | Within the configured freshness objective. |
| `status=degraded`, `reason=stale` | Warning when `lag_seconds` exceeds `max_lag_seconds` (120 seconds by default); page if it reaches 300 seconds. |
| `status=degraded`, `reason=last_run_failed` | Warn on the first failure; page after 3 consecutive failures or 2 minutes continuously degraded, whichever comes first. Tune this to the actual scheduler interval. |
| `status=degraded`, `reason=no_successful_run` | Check worker startup, the external scheduler, Redis heartbeat, and persisted cursor. Allow only the documented deployment startup grace; page if no successful pass occurs within 120 seconds after scheduling should have begun. |
| HTTP `503`, `status=down`, `reason=database_unreachable` | Page immediately: indexer writes cannot be committed. |

Use the 120-second threshold as a warning boundary and 300 seconds as a
starting critical boundary, not a universal SLA. Set the scheduler interval
well below the warning boundary (30 seconds is a reasonable starting point)
and revisit both thresholds against observed Horizon latency, batch duration,
and recovery requirements. A pass handles one page only, so a growing backlog
may require repeated passes even when the most recent pass is successful.
`index_transactions` is not currently on the Celery beat schedule: an external
scheduler must invoke it and persist/pass its returned cursor. Without that,
the probe will remain degraded with `no_successful_run`; a health check alone
cannot make ingestion happen.

#### Verify the probe and alert wiring

1. From the same network path used by monitoring, query the endpoint and check
   the HTTP code and health fields. Keep `last_error` out of broad logs or
   dashboards; the health endpoint is unauthenticated.

   ```bash
   response=$(curl --silent --show-error --write-out '\n%{http_code}' \
     http://localhost:8000/api/v1/indexer/health)
   http_code=${response##*$'\n'}
   body=${response%$'\n'*}
   printf 'HTTP %s\n' "$http_code"
   printf '%s\n' "$body" |
     jq '{status, reason, lag_seconds, max_lag_seconds, consecutive_failures,
          last_attempt_at, last_success_at,
          database: .components.database.status,
          state_store: .components.state_store.status}'
   ```

2. Confirm `max_lag_seconds` matches `TX_INDEXER_HEALTH_MAX_LAG_SECONDS` in
   the running deployment, and compare `last_success_at` with the current UTC
   time. Confirm that scheduled passes advance the persisted cursor and that
   a caught-up pass can return `fetched: 0`.
3. In staging, set a short positive lag threshold, run one successful pass,
   then wait beyond that threshold. Verify that the probe returns HTTP 200 with
   `status=degraded` and `reason=stale`, and that the warning rule fires. Restore
   the production threshold after the check. Do not induce a production
   database outage to test the `down` alert; validate that rule with a
   controlled monitoring test or the existing health tests.
4. Verify the monitoring system pages for HTTP 503 and applies the configured
   failure/staleness escalation. Resolve the test alert and confirm it clears
   after the probe returns to `ok`.

The endpoint is intentionally unauthenticated and may expose a short,
truncated error string. Restrict its network exposure to trusted health
monitoring paths, avoid publishing response bodies externally, and do not put
credentials or sensitive upstream response content in alert labels. Redis
heartbeat loss is fail-open for ingestion but appears as degraded health; check
the worker and Redis rather than treating it as proof of a database outage.

## Query path hardening (#716)

The read side (`GET /api/v1/indexer/transactions`) accepts eleven optional
filters. Everything a caller sends is untrusted, so the path is built in two
layers:

1. **`app/services/tx_indexer_query.py` — validate, then bind.**
   - `transaction_hash`: 64 hex characters, lowercased. Anything else (including
     `'; DROP TABLE ...`) is a `422`.
   - `account`: a syntactically valid Stellar public key, normalized through
     `app.utils.wallet_address.normalize`; it is compared against
     `from_address` **or** `to_address`.
   - `asset_code`: 1-12 alphanumerics, uppercased.
   - `status`: one of `pending`, `confirmed`, `failed` (from `PaymentStatus`).
   - `type`: lowercase label grammar `^[a-z][a-z0-9_]{0,31}$`.
   - `outage_id`: `^[A-Za-z0-9_-]{1,64}$`.
   - `min_amount` / `max_amount`: coerced to exact `BIGINT` stroops, range
     checked, and `min <= max` enforced. Floats, booleans and `2**63` are
     rejected.
   - `created_after` / `created_before`: real `datetime`s with the ordering
     enforced.
   - `sort_by`: resolved through the `{created_at, confirmed_at, amount,
     status}` whitelist; `sort_dir` through `{asc, desc}`. The repository looks
     the **whitelisted name** up in its column map, so a caller can never name a
     column (or inject SQL through the order-by).
   - `limit`: 1-200.
2. **Repository binds every value.** `TxIndexerRepository.search` filters with
   SQLAlchemy comparison operators (`==`, `>=`, `<=`, `OR`), i.e. every value
   becomes a statement parameter. There is no `text()` or f-string SQL in the
   query path, and the ORDER BY clause is a column object from the map above.

The endpoint maps `TxIndexerQueryError` to a coded `422` with the reason, so a
bad filter is a clear client error rather than a 500 — and a rejected filter
never reaches the database.

`escape_like()` is exported for any future prefix search: `%`, `_` and `\` are
escaped so user text cannot turn a bounded lookup into a full scan.

## Distributed tracing (#715)

Spans use the project-wide OTel setup (`app/core/tracing.py`), which is
initialised once in `app/main.py` and exported over OTLP when
`OTEL_EXPORTER_OTLP_ENDPOINT` is set. One ingest pass is one trace:

| Span | Parent | Key attributes |
| --- | --- | --- |
| `tx_indexer.run_once` | (root of the pass) | `tx_indexer.component`, `tx_indexer.cursor_present`, `tx_indexer.fetched`, `tx_indexer.inserted` |
| `tx_indexer.fetch_page` | `run_once` | `tx_indexer.batch_size`, `tx_indexer.cursor_present`, `tx_indexer.next_cursor_present` |
| `tx_indexer.persist` | `run_once` | `tx_indexer.fetched`, `tx_indexer.inserted` |

* **Retries are span events**, not spans: each backoff adds a `retry` event on
  `fetch_page` with `attempt`, `delay_seconds` and `error.type`, so a flappy
  Horizon shows up as a single span with a burst of events instead of a span
  forest.
* **Failures** record the exception (`exception` event) and set the span status
  to `ERROR`; the pass and the failing child both carry it, so a trace search
  for `ERROR` finds the ingest, not just the leaf.
* **Context propagation:** the active W3C `traceparent` is sent on the Horizon
  request, so an instrumented upstream joins the same trace. No active span
  means no header — the client stays a plain HTTP call.
* The tracer is injectable (`TxIndexer(..., tracer=...)`); production uses the
  module tracer and tests assert span shape against an in-memory exporter
  without touching the process-global provider.

> Note: `get_current_traceparent()` previously emitted an extra `0` in front of
> the flags field (`...-001`), which is not a valid W3C `traceparent`, so
> receivers dropped the context. This PR fixes the header to the 2-hex flags
> form; it also repairs propagation for webhook deliveries, which use the same
> helper.

## Tests

`tests/test_tx_indexer_retry.py` covers the backoff curve, jitter bounds,
retryable-vs-final classification, exhaustion semantics, the retry path through
`TxIndexer.run_once`, record parsing, and the `ON CONFLICT` dedupe (Postgres
marked). Sleep and RNG are injected, so the suite never waits.

`tests/test_tx_indexer_health.py` covers state transitions and JSON
round-tripping, the fail-open Redis behaviour, every status/reason branch of
the probe, the heartbeat written by `TxIndexer.run_once`, and the endpoint's
200/503 mapping against a stubbed store and database probe.

`tests/test_tx_indexer_sql_safety.py` covers the validators (including
injection payloads in every field), inverted ranges, the sort whitelist, the
`LIKE` escaping helper, filtered search against real rows, a compiled-statement
assertion that the hash value is a bind parameter and absent from the SQL text,
and the endpoint's `422` mapping — each followed by a `SELECT count(*)` proving
the table survived.

`tests/test_tx_indexer_tracing.py` asserts the span tree (names, shared trace
id, parent span id), pass attributes, retry events, `ERROR` status and recorded
exceptions on fetch/sink failures, `traceparent` forwarding (and absence without
an active span), and that a non-recording tracer changes nothing.
