# ApexChainx Backend

![Python](https://img.shields.io/badge/python-3.11+-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-green) ![PostgreSQL](https://img.shields.io/badge/postgres-15+-blue) ![Stellar](https://img.shields.io/badge/Stellar-Soroban-blueviolet) ![License](https://img.shields.io/badge/license-MIT-lightgrey)

> FastAPI backend for automated SLA management, outage tracking, Stellar blockchain payments, and audit infrastructure.

## Architecture

ApexChainx is a 3-repo monorepo split across frontend, backend, and smart contracts:

| Repo | Role |
|------|------|
| `apexchainx-fe` | Frontend UI |
| `apexchainx-be` | **Backend and integration layer** (this repo) |
| `apexchainx-contracts` | Soroban smart contracts |

**System flow:** `User → FE → BE → Contracts → BE → FE`

The frontend never calls contracts directly. The backend is the sole bridge between the UI and on-chain execution. All Soroban interactions are brokered exclusively through `apexchainx-be`.

### System Diagram

```mermaid
graph TD
    User([👤 User])
    FE[apexchainx-fe\nFrontend UI]
    BE[apexchainx-be\nBackend API]
    DB[(PostgreSQL)]
    Redis[(Redis)]
    Celery[Celery Workers]
    SorobanAdapter[Soroban Adapter]
    Contract[apexchainx-contracts\nSoroban Smart Contracts]
    Stellar[Stellar Network]

    User -->|HTTP/S| FE
    FE -->|REST API| BE
    BE -->|SQLAlchemy ORM| DB
    BE -->|Cache / Rate limit| Redis
    BE -->|Enqueue tasks| Celery
    Celery -->|Read/Write| DB
    BE -->|SLA settlement| SorobanAdapter
    SorobanAdapter -->|XDR invoke| Contract
    Contract -->|On-chain tx| Stellar
    Stellar -->|Tx result| SorobanAdapter
    SorobanAdapter -->|Settlement result| BE
    BE -->|Response| FE
    FE -->|UI update| User
```

For detailed sub-diagrams (SLA compute flow, webhook delivery, auth token flow, middleware stack, component dependency map) see [docs/DIAGRAMS.md](docs/DIAGRAMS.md).

## Overview

ApexChainx is a 3-repo

`apexchainx-be` is a FastAPI application that serves as the central processing layer for the ApexChainx platform.

It is responsible for:


- **Outage management** — create, update, resolve, and search outages with full lifecycle tracking
- **SLA computation** — calculate MTTR-based SLA outcomes with penalty and reward logic
- **Audit logging** — immutable audit trail with correlation IDs across all operations
- **Stellar payments** — bridge to Soroban smart contracts for SLA-triggered settlements
- **Webhook delivery** — signed, versioned event delivery with retry and idempotency support
- **Analytics** — SLA performance aggregation, trends, snapshots, and CSV/JSON exports

The `outages` and `sla` domains are the strongest and most integration-focused. The audit domain records all state-changing operations immutably. Other domains (`auth`, `payments`, `wallets`, `jobs`, `webhooks`) are fully routed but vary in infrastructure depth.

## Tech Stack

All runtime dependencies are pinned in [requirements.txt](requirements.txt). No floating version ranges are used.

| Component | Technology |
|-----------|------------|
| Language | Python 3.11+ |
| Framework | FastAPI |
| ORM | SQLAlchemy |
| Database | PostgreSQL |
| Migrations | Alembic |
| Settings | Pydantic Settings |
| Task Queue | Celery |
| HTTP Client | HTTPX |
| Blockchain | Stellar / Soroban |

Dependencies are declared in [requirements.txt](requirements.txt).

## Active Routes

The app entrypoint is [app/main.py](app/main.py). Routes are wired through [app/api/v1/router.py](app/api/v1/router.py).

Current active routes:

- `/health` — liveness and readiness probes
- `/api/v1/audit` — immutable event audit log
- `/api/v1/block-poller` — Stellar block poller status and OpenAPI docs
- `/api/v1/jobs`
- `/api/v1/outages` — full outage lifecycle management
- `/api/v1/sla` — SLA computation, analytics, and exports
- `/api/v1/sla/disputes` — file, list, and resolve SLA disputes
- `/api/v1/auth`
- `/api/v1/payments`
- `/api/v1/indexer` — read access to transactions ingested by TxIndexer ([docs](docs/TX_INDEXER.md))
- `/api/v1/webhooks`
- `/api/v1/wallets`
- `/api/v1/indexer` — TxIndexer ingest health probe (`GET /api/v1/indexer/health`)

Module maturity:

- **Strongest integration**: `outages`, `sla`, `audit`
- **Active with lighter implementations**: `auth`, `payments`, `wallets`
- **Infrastructure-dependent**: `jobs`, `webhooks`, `sla/disputes` (require Redis and Celery for full behavior)

Dormant or contributor-only paths:

- `app/services/outage_store.py` — legacy helper, not part of the routed runtime
- `CONTRACT_EXECUTION_MODE` — controls whether the local SLA adapter or the Soroban contract bridge is active

## Outage and SLA Flow

The core backend lifecycle for outage resolution and SLA settlement:

1. Create or update an outage
2. Resolve the outage with `mttr_minutes`
3. Compute the SLA outcome (penalty or reward) via MTTR-based policy evaluation
4. Persist the resulting SLA record and emit an audit event
5. Optionally trigger a Stellar payment via the contract adapter
6. Return the resolved outage and SLA result to the frontend

Key implementation files:

| File | Role |
|------|------|
| `app/api/v1/endpoints/outages.py` | Outage route handlers |
| `app/api/v1/endpoints/sla.py` | SLA route handlers |
| `app/repositories/outage_repository.py` | Outage DB access |
| `app/repositories/sla_repository.py` | SLA DB access |
| `app/services/sla/sla_calculator.py` | MTTR-based SLA computation |
| `app/services/sla/config.py` | SLA policy thresholds and penalty/reward configuration |
| `app/services/audit_log.py` | Audit event emission service |

The backend includes both a local SLA execution path and a Soroban contract adapter. The local adapter is the default. Contract-backed execution is enabled via `CONTRACT_EXECUTION_MODE` in the environment.

## Project Structure

```text
apexchainx-be/
├── alembic/                 # database migration config and versions
├── app/
│   ├── api/v1/endpoints/    # FastAPI route handlers
│   ├── core/                # settings and application config
│   ├── db/                  # SQLAlchemy base and session setup
│   ├── middleware/          # correlation ID and payload size middleware
│   ├── models/              # Pydantic and ORM models
│   ├── repositories/        # DB access layer
│   ├── services/            # domain logic and utilities
│   ├── tasks/               # Celery task modules
│   └── utils/               # helpers such as exporters and analytics
├── docs/                    # project and integration documentation
├── tests/                   # test suite
├── requirements.txt
└── README.md
```

## Local Setup

### Prerequisites

Ensure all prerequisites are installed before proceeding.

- Python 3.11+ recommended
- PostgreSQL
- pip
- A virtual environment tool (venv or equivalent)

### Clone the Repository

```bash
git clone https://github.com/ApexChainx/ApexChainx-Backend.git
cd ApexChainx-Backend
```

### Install Dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Configure Environment

Copy the example environment file and fill in your values:

```bash
cp .env.example .env
# Edit .env with your actual configuration values
```

**SECURITY WARNING**: Never commit `.env` to version control. The `.env.example` file contains placeholder values only.

See  in the repo root for the full list of supported variables and their default values.

### Environment Validation

Startup fails fast on misconfiguration. The following rules are enforced:

- `API_V1_PREFIX` must start with `/`
- `DATABASE_URL` must include a URL scheme
- `ALLOWED_ORIGINS` must be valid `http` or `https` origins
- `STELLAR_NETWORK` and `CONTRACT_EXECUTION_MODE` must be recognised values
- When `CELERY_TASK_ALWAYS_EAGER=false`, both `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND` must be present

### Run Migrations

```bash
alembic upgrade head
```

A migration verification helper is available at `tests/test_verify_migrations.py` to validate the Alembic chain and confirm the database matches the head revision.

### Seed Demo Data (Local)

After migrations, load deterministic sample outages, SLA results, and payments for demos:

```bash
python scripts/seed_data.py --dry-run   # show what will be created
python scripts/seed_data.py             # seed (idempotent; skips existing seed rows)
python scripts/seed_data.py --reset     # replace seed rows only
```

The script refuses to run when `ENVIRONMENT=production` (or `prod`) unless `--force` is passed. Seed outage IDs start with `seed-outage-`.

### Start the API

```bash
uvicorn app.main:app --reload
```

The backend will be available at:

| Endpoint | URL |
|----------|-----|
| Base | `http://localhost:8000` |
| Swagger UI | `http://localhost:8000/docs` |
| Liveness | `http://localhost:8000/health/liveness` |
| Readiness | `http://localhost:8000/health/readiness` |
| Legacy health | `http://localhost:8000/health` |

### Minimal local run with smoke test

This path was written from the code and configuration; adjust if your machine differs.

1. Create the database named in `DATABASE_URL` (for example `createdb apexchainx`) and start Redis.
2. In `.env`, keep `ENVIRONMENT=local` and point `DATABASE_URL` at your database.
   `CELERY_TASK_ALWAYS_EAGER=true` (the value in `.env.example`) means no worker is needed.
3. Migrate and start:

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

4. In a second terminal:

```bash
curl -s http://localhost:8000/health/liveness
# {"status":"ok","timestamp":"..."}
curl -s http://localhost:8000/health/readiness
# 200 with "status":"ok" (or "warn"); 503 with "status":"down" if Postgres or Redis is unreachable
```

`.env` may only contain settings declared in `app/core/config.py`: unknown keys stop startup.
`LOG_LEVEL`, `LOG_FORMAT` and `OTEL_*` are read from the process environment, so export them in your shell instead.

### Post-Deploy Smoke Test

Run the smoke script against a deployed API to verify health, auth, outage creation, SLA computation, and read paths:

```bash
python scripts/smoke_test.py --base-url http://localhost:8000
# or reuse an existing account:
python scripts/smoke_test.py --base-url https://api.apexchainx.com --email smoke@example.com --password '<password>'
```

The script prints `PASS`/`FAIL` per step and exits non-zero on failure. It never prints tokens or passwords. Each run creates one `smoke-*` outage; delete it with an admin token if needed.

## Authentication

All API routes are under `/api/v1`. Sign in with email and password to get a bearer token.

```bash
# Register (always creates an engineer). Passwords need 8+ characters with
# upper and lower case letters, a digit and a special character.
curl -s -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"dev@example.com","password":"<your-password>","full_name":"Dev User"}'

curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"dev@example.com","password":"<your-password>"}'
# {"access_token":"...","refresh_token":"...","token_type":"bearer","expires_in":3600,"user":{...}}

curl -s http://localhost:8000/api/v1/auth/me -H "Authorization: Bearer $ACCESS_TOKEN"
```

- Renew with `POST /api/v1/auth/refresh` and body `{"refresh_token":"..."}`; end the session with `POST /api/v1/auth/logout`.
- Roles are matched exactly. An endpoint that requires `engineer` rejects an `admin` token with 403, and the reverse.
- Public registration cannot create an admin. Existing admins use `POST /api/v1/auth/admin/users`; for the first one in a
  local database, run `UPDATE users SET role = 'admin' WHERE email = 'dev@example.com';` and log in again.
- Login, register and refresh are rate limited and can return 429.

**API keys.** Admins can manage keys at `/api/v1/api-keys` (`POST`, `GET`, `DELETE /{key_id}`). The raw `ak_...` value is
shown once. A dependency for the `X-Api-Key` header exists in `app/core/security.py`, but no route uses it yet,
so use bearer tokens to call protected endpoints.

## Verification Notes

![Verified](https://img.shields.io/badge/status-stabilized-brightgreen)

As of the latest stabilization pass:

- Python modules compile cleanly
- `app.main` imports successfully
- `/health` returns `200`

To exercise outage and SLA routes meaningfully, a reachable PostgreSQL instance is required because those routes depend on the database layer.

## Current Limitations

This backend is stabilized but not feature-complete. Known limitations:

- `auth` and `wallets` are active but currently backed by lightweight in-memory stores rather than durable identity infrastructure
- `jobs` and `webhooks` are routed, but rely on optional worker infrastructure (Redis, Celery) to be fully operational outside eager or local modes
- the contract path exists, but the default runtime favors the local adapter mode
- documentation and contributor expectations should follow the routed API surface, not every helper or legacy module under `app/services`
- SLA dispute resolution requires Redis and Celery for async notification delivery

## Security Guidelines

### For Contributors

See [docs/STELLAR_INTEGRATION.md](docs/STELLAR_INTEGRATION.md) for Stellar-specific security requirements including key management and testnet/mainnet separation.


**Never commit sensitive information:**

- API keys, secret keys, or passwords
- Private keys for any blockchain network
- Database connection strings with credentials
- JWT secrets or encryption keys
- Personal access tokens

**Always use environment variables for:**

- Database credentials
- API keys and secrets
- Blockchain private keys
- JWT signing secrets
- External service credentials

**Documentation examples must:**

- Use placeholder values clearly marked as examples
- Never include real credentials or keys
- Include security warnings where sensitive operations are discussed
- Show secure patterns (environment variables, secure key management)

### Environment Variables Reference

```env
# Database
DATABASE_URL=postgresql://user:password@localhost:5432/apexchainx
```

```env
# Authentication
SECRET_KEY=your-random-secret-here
```

```env
# Stellar Blockchain
STELLAR_NETWORK=testnet
CONTRACT_EXECUTION_MODE=local_adapter
```

```env
# Task Queue (CELERY_TASK_ALWAYS_EAGER is opt-in and only valid when ENVIRONMENT=local|test)
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/1
CELERY_TASK_ALWAYS_EAGER=true
```

```env
# API configuration
API_V1_PREFIX=/api/v1
ALLOWED_ORIGINS=http://localhost:3000,https://app.apexchainx.com
```

### Reporting Security Issues

If you discover a security vulnerability:

1. Do not create a public issue
2. Email security@apexchainx.com with details
3. Allow time for the issue to be addressed before public disclosure

## Security Operations

- [docs/SECRET_MANAGEMENT.md](docs/SECRET_MANAGEMENT.md)
- [docs/ACCOUNT_LOCKOUT.md](docs/ACCOUNT_LOCKOUT.md)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for branch conventions, commit style, and PR process.

See also [SECURITY.md](SECURITY.md) for reporting and webhook verification, [.env.example](.env.example) for every
setting, and [alembic/README.md](alembic/README.md) for migrations.

All contributions must target a feature branch. Direct pushes to  are not accepted.

## Additional Documentation

- [docs/API.md](docs/API.md) — full API reference with request/response examples
- [docs/API_VERSIONING.md](docs/API_VERSIONING.md) — API versioning and deprecation policy
- [docs/CONFIG_REFERENCE.md](docs/CONFIG_REFERENCE.md) — settings, environment loading and startup validation
- [docs/IDEMPOTENCY.md](docs/IDEMPOTENCY.md) — `Idempotency-Key` scope, TTL and conflict semantics
- [docs/STELLAR_INTEGRATION.md](docs/STELLAR_INTEGRATION.md) — Soroban contract integration and payment flow
- [docs/WEBHOOK_INTEGRATION.md](docs/WEBHOOK_INTEGRATION.md) — webhook signing, delivery, and retry
- [docs/BLOCK_POLLER.md](docs/BLOCK_POLLER.md) — block polling, sanitization, rate limits, and backoff
- [docs/CODEX_CONTEXT.md](docs/CODEX_CONTEXT.md) — contributor context and session inventory
- [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md) — high-level project positioning and goals
- [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) — tables and relationships
- [app/tasks/README.md](app/tasks/README.md) — Celery worker, beat schedule and retries

## Dependency Policy

See [SECURITY.md](SECURITY.md#dependency-updates).

## Release and Deploy Checklist

1. Validate configuration. The app calls `validate_critical_settings` at import, so this fails fast on a bad environment:
   ```bash
   python -c "import app.main"
   ```
2. Back up the database, then apply migrations:
   ```bash
   alembic upgrade head
   alembic current
   ```
3. Deploy the API, then the Celery worker and beat (see [app/tasks/README.md](app/tasks/README.md)).
4. Smoke test:
   ```bash
   curl -fsS http://localhost:8000/health/liveness
   curl -fsS http://localhost:8000/health/readiness
   ```
5. Roll back: redeploy the previous image. Only run `alembic downgrade <revision>` if the old code cannot run against the new schema, and check that migration's `downgrade()` first.

## Tests

The test suite lives in `tests/`. Key test files:

| File | Coverage |
|------|----------|
| `tests/test_outage_lifecycle.py` | Outage create/resolve/search lifecycle |
| `tests/test_sla_analytics.py` | SLA analytics aggregation |
| `tests/test_contract_parity.py` | Local vs contract adapter parity |
| `tests/test_webhook_signature_versioning.py` | Webhook signing and versioning |
| `tests/test_config_validation.py` | Startup configuration validation |
| `tests/test_block_poller.py` | Block poller sanitization, rate limits, retries, and cursor flow |
| `tests/test_verify_migrations.py` | Alembic migration chain integrity |
| `tests/test_analytics_export.py` | CSV and JSON export correctness |
| `tests/test_payload_guardrails.py` | Payload size middleware enforcement |

Run tests:

```bash
pytest tests/
```

Run a single test file:

```bash
pytest tests/test_outage_lifecycle.py -v
```

## Middleware

| Middleware | File | Behaviour |
|-----------|------|-----------|
| Correlation ID | `app/middleware/correlation.py` | Injects `X-Correlation-ID` header and request logging context on every request |
| Payload size guard | `app/middleware/payload_size.py` | Enforces a cumulative payload size limit; rejects oversized requests |

## Structured Logging

`app/core/logging_config.py` emits standardized log records. With `LOG_FORMAT=json`, each line is one JSON object. Every record includes `timestamp`, `level`, `message`, `logger`, `service`, `request_id`, `correlation_id`, `user`, and `route`. `request_id` mirrors `correlation_id` for compatibility. The correlation middleware fills the request fields; auth dependencies fill `user` (user email/id or `service:<key_id>`). Use `get_structured_logger(__name__)` from `app/utils/logging.py` for application logs.

## Error responses

Errors use `application/problem+json`. Read `status` and `error_code`; `detail` is for humans.
Every response carries `X-Correlation-ID`, so quote it when reporting a problem.

```json
{
  "type": "about:blank",
  "title": "Not Found",
  "status": 404,
  "detail": "Payment not found",
  "correlation_id": "...",
  "error_code": "not_found"
}
```

| Status | Default `error_code` |
|--------|----------------------|
| 400 | `validation_error` |
| 401 | `unauthorized` (login failures use `invalid_credentials`) |
| 403 | `forbidden` |
| 404 | `not_found` |
| 409 | `conflict` |
| 413 | `payload_too_large` |
| 415 | `unsupported_media_type` |
| 422 | `unprocessable_entity` |
| 429 | `rate_limited` |
| 500 | `internal_error` |
| 503 | `service_unavailable` |

The shape varies slightly by source:

- Request validation failures (422) have `errors[]` with `pointer`, `type` and `message`, and no `error_code`.
- When an endpoint raises a structured detail (for example a refused payment transition), `detail` is
  `"Request failed."`, the data is in `errors[]`, and there is no `error_code`.
- Domain errors and database conflicts use a `https://developer.apexchainx.io/errors/{status}` value for `type`.

The full code registry is in [docs/ERROR_CODES.md](docs/ERROR_CODES.md).

## Observability

**Logs** go to stdout. Set `LOG_LEVEL` (default `INFO`) and `LOG_FORMAT=json` for JSON lines with `timestamp`,
`level`, `logger`, `message`, `correlation_id` and, for exceptions, `exception`. Export these in the shell; they are not `.env` keys.

**Tracing** uses OpenTelemetry (FastAPI, SQLAlchemy, httpx and Redis). Set `OTEL_EXPORTER_OTLP_ENDPOINT`
(and optionally `OTEL_EXPORTER_OTLP_HEADERS`) to export over OTLP gRPC; otherwise spans print to the console.
Sampling is 1% when `ENVIRONMENT` is `staging`, `prod` or `production`, and 100% elsewhere.

**Metrics** need an engineer token:

```bash
curl -s -H "Authorization: Bearer $ACCESS_TOKEN" http://localhost:8000/api/v1/metrics             # JSON
curl -s -H "Authorization: Bearer $ACCESS_TOKEN" http://localhost:8000/api/v1/metrics/prometheus  # Prometheus text
```

**Health** endpoints need no token:

| Endpoint | Meaning |
|----------|---------|
| `GET /health/liveness` | The process is up. |
| `GET /health/readiness` | 503 if the database or Redis is down; 200 with `warn` for a busy pool, a large webhook dead-letter queue, or audit database or revocation store trouble. |
| `GET /api/v1/indexer/health` | Transaction indexer lag; see [docs/TX_INDEXER.md](docs/TX_INDEXER.md). |
| `GET /health` | Deprecated; redirects (308) to liveness. |

## Analytics and Exports

SLA analytics are served through `/api/v1/sla` and support:

- aggregated performance summaries
- trend windows over configurable time ranges
- point-in-time snapshots
- CSV and JSON export via `app/utils/analytics_exporter.py`

Exports are available at  and .

## Database Migrations

Migrations are managed with Alembic. The chain lives in `alembic/versions/` and covers:

- initial tables (outages, SLA results, payments)
- operational tables and audit correlation
- SLA analytics snapshots and latest-flag
- token families and auth rate limiting
- wallet persistence and payment deduplication
- webhook secret metadata and signature versioning
- job retry tracking and SLA latest backfill

Run `alembic history --verbose` to inspect the full chain with revision details. Run `alembic current` to see the active revision on your database. Use `tests/test_verify_migrations.py` to confirm your database is at head.

Key revisions:

| Revision | Description |
|----------|-------------|
|  | Initial tables: outages, SLA results, payments |
|  | Operational tables and audit events |
|  | SLA analytics snapshots |
|  | Token families |
|  | Wallet persistence |
|  | Payment deduplication |
|  | Audit correlation IDs |
|  | Webhook signature versioning |

## Background Tasks

SLA dispute resolution notifications are delivered asynchronously via Celery when `CELERY_TASK_ALWAYS_EAGER=false`.


Background task modules live in `app/tasks/`:

| Module | Purpose |
|--------|---------|
| `celery_app.py` | Celery application factory |
| `sla_tasks.py` | Async SLA computation and settlement tasks |
| `webhook_tasks.py` | Async webhook delivery with retry logic |

Tasks run eagerly (in-process) when `CELERY_TASK_ALWAYS_EAGER=true`. The default
is `false`, and `true` is rejected at startup unless `ENVIRONMENT` is `local` or
`test` — eager mode silently disables retry/backoff, circuit-breaker and
dead-letter handling, so it is opt-in for local work only. Production must leave
it `false` and provide Redis URLs.

## Payments and Wallets

All payment amounts are denominated in USDC on the Stellar network.

See [docs/PAYMENT_SETTLEMENT.md](docs/PAYMENT_SETTLEMENT.md) for payment states and recovery. SLA rules are documented in
`app/services/sla_service.py` and the webhook contract in `app/services/webhook_service.py`.


The `payments` and `wallets` domains handle SLA-triggered financial settlements:

- **Payments** — record and query Stellar payment transactions linked to SLA outcomes
- **Wallets** — register and resolve Stellar wallet addresses per entity
- Both are fully routed but backed by in-memory stores in the current release; persistence is planned for a future iteration.

## Changelog

See [git log](https://github.com/ApexChainx/ApexChainx-Backend/commits/main) for the full commit history.
