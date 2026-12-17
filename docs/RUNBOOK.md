# ApexChainx Backend – Docker Runbook

## Prerequisites

- Docker Engine 24+ and Docker Compose v2 (or `docker compose` plugin)
- An `.env` file in the project root (copy from `.env.example`)

## Build & Run

```bash
# Build and start all services in the background
docker compose up --build -d

# Follow logs
docker compose logs -f

# Stop everything
docker compose down

# Stop and remove volumes (destroys database data)
docker compose down -v
```

### Service URLs

| Service   | URL                                    |
|-----------|----------------------------------------|
| API       | http://localhost:8000                  |
| API docs  | http://localhost:8000/docs             |
| Postgres  | localhost:5432 (via host, if exposed)  |
| Redis     | localhost:6379 (via host, if exposed)  |

## Configuration

### Required environment variables

| Variable         | Description                        | Example                                                       |
|------------------|------------------------------------|---------------------------------------------------------------|
| `DATABASE_URL`   | Postgres connection string         | `postgresql://postgres:password@postgres:5432/apexchainx`     |
| `CELERY_BROKER_URL` | Redis URL for Celery broker     | `redis://redis:6379/0`                                        |
| `CELERY_RESULT_BACKEND` | Redis URL for Celery results | `redis://redis:6379/0`                                        |
| `SECRET_KEY`     | Application secret key             | `openssl rand -hex 32`                                        |
| `JWT_SECRET_KEY` | JWT signing key                    | `openssl rand -hex 32`                                        |

**Important:** Inside Docker Compose, service hostnames (`postgres`, `redis`) must be used instead of `localhost`. The compose file overrides `DATABASE_URL`, `CELERY_BROKER_URL`, and `CELERY_RESULT_BACKEND` automatically to point at the correct containers.

### Copy `.env.example` and customise

```bash
cp .env.example .env
# Edit .env with your secrets and settings
```

## Running Migrations

```bash
# Run Alembic migrations against the running database
docker compose exec web alembic upgrade head

# Check current migration status
docker compose exec web alembic current

# Create a new migration (requires write access to alembic/versions)
docker compose exec web alembic revision --autogenerate -m "description"
```

## Health Checks

All endpoints return JSON.

| Endpoint               | Purpose              | Expected response                  |
|------------------------|----------------------|------------------------------------|
| `GET /health`          | Legacy health check  | `{"status": "ok"}`                 |
| `GET /health/liveness` | Container liveness   | `{"status": "ok", "timestamp": …}` |
| `GET /health/readiness`| Readiness + deps     | `{"status": "ok", "dependencies": …}` |

The Docker `HEALTHCHECK` uses `/health/liveness` every 30 s.

## Service Management

### Scale workers

```bash
docker compose up -d --scale worker=3
```

### Run one-off commands

```bash
# Open a Python shell in the web container
docker compose run --rm web python

# Run a specific management command
docker compose run --rm web alembic upgrade head
```

## Troubleshooting

### Container exits immediately

1. Check logs: `docker compose logs web`
2. Verify `.env` exists and has required values
3. Ensure `DATABASE_URL` uses `postgres` as the hostname (not `localhost`)

### Database connection refused

1. Verify Postgres is healthy: `docker compose ps postgres`
2. Check Postgres logs: `docker compose logs postgres`
3. Ensure `POSTGRES_USER` / `POSTGRES_PASSWORD` in `.env` match the values in `services.postgres.environment`

### Read-only filesystem errors

The web, worker, and beat containers run with `read_only: true`. A tmpfs volume is mounted at `/tmp` for temporary writes. If an application component needs to write elsewhere, ensure that path is either:

- Mounted as a tmpfs volume
- Mounted from a persistent volume
- Configured to use `/tmp` via an environment variable

### Permission errors on bind mounts

If you bind-mount the project directory (e.g., for development), the `appuser` (uid 1000) inside the container must have read/write access to the relevant files.

### Celery tasks not executing

1. Verify Redis is healthy: `docker compose ps redis`
2. Check worker logs: `docker compose logs worker`
3. Ensure `beat` is running (schedules periodic tasks): `docker compose ps beat`
4. Verify `CELERY_BROKER_URL` points to `redis://redis:6379/0`

---

## Incident Response

This section covers on-call triage for the six most common production failure modes.
Each scenario follows the same structure: **Symptoms → Triage → Mitigation → Follow-up**.

> **General principles**
> - Always check `/health/readiness` first — it surfaces dependency failures in a single call.
> - Open an incident channel / war-room ticket before you start changing things.
> - Prefer read-only commands during triage; escalate to mutations only when you understand the blast radius.
> - Record every command run and its output in the incident ticket.

---

### Scenario 1 — PostgreSQL Down

#### Symptoms

- `GET /health/readiness` returns `503` with `"database": "unhealthy"` or connection-refused error.
- API endpoints that touch the DB return `500` or `503`.
- `docker compose logs web` shows repeated `psycopg2.OperationalError` or `sqlalchemy.exc.OperationalError`.
- Alembic migrations fail on startup.

#### Triage

```bash
# 1. Check container / pod status
docker compose ps postgres                          # Docker
kubectl get pods -l app=postgres -n <namespace>     # Kubernetes

# 2. Inspect logs for the Postgres process
docker compose logs --tail=100 postgres
kubectl logs -l app=postgres -n <namespace> --tail=100

# 3. Attempt a direct connection to confirm credentials are correct
docker compose exec postgres psql -U postgres -c "SELECT 1;"

# 4. Check disk space — Postgres stops accepting writes when the volume is full
docker compose exec postgres df -h /var/lib/postgresql/data
kubectl exec -it <postgres-pod> -- df -h /var/lib/postgresql/data

# 5. Check for lock contention or runaway queries
docker compose exec postgres psql -U postgres -c \
  "SELECT pid, now()-query_start AS duration, query, state
   FROM pg_stat_activity
   WHERE state != 'idle'
   ORDER BY duration DESC LIMIT 20;"
```

#### Mitigation

```bash
# Restart the Postgres container (Docker)
docker compose restart postgres

# Force-kill a blocking query (use PID from triage step 5)
docker compose exec postgres psql -U postgres -c "SELECT pg_terminate_backend(<pid>);"

# Kubernetes — rolling restart
kubectl rollout restart deployment/postgres -n <namespace>

# If the volume is full: free space or expand PVC, then restart
kubectl edit pvc postgres-data -n <namespace>   # increase storage request
```

After Postgres recovers, restart the API workers so SQLAlchemy connection pools are re-established:

```bash
docker compose restart web worker beat
kubectl rollout restart deployment/apexchainx-backend -n <namespace>
```

#### Follow-up

- Add or tune a Postgres disk-usage alert (threshold: 80 %).
- Review `pg_stat_bgwriter` for checkpoint pressure indicating the need for tuning.
- Confirm migrations are at head: `alembic current`.

---

### Scenario 2 — Redis Down

#### Symptoms

- Celery tasks queue but never execute; `CELERY_TASK_ALWAYS_EAGER=false`.
- Webhook deliveries stop; no retry attempts in `docker compose logs worker`.
- SLA dispute notifications silently dropped.
- `GET /health/readiness` shows `"broker": "unhealthy"` (if readiness probe checks Redis).
- `docker compose logs worker` shows `kombu.exceptions.OperationalError` or `redis.exceptions.ConnectionError`.

#### Triage

```bash
# 1. Check container status
docker compose ps redis
kubectl get pods -l app=redis -n <namespace>

# 2. Logs
docker compose logs --tail=100 redis
kubectl logs -l app=redis -n <namespace> --tail=100

# 3. Ping Redis directly
docker compose exec redis redis-cli ping          # should return PONG

# 4. Check memory usage — Redis will start evicting keys when maxmemory is hit
docker compose exec redis redis-cli info memory | grep used_memory_human

# 5. Check connected clients and rejected connections
docker compose exec redis redis-cli info clients
docker compose exec redis redis-cli info stats | grep rejected_conn
```

#### Mitigation

```bash
# Restart Redis (Docker)
docker compose restart redis

# Kubernetes rolling restart
kubectl rollout restart deployment/redis -n <namespace>

# After Redis recovers, restart Celery workers so they reconnect
docker compose restart worker beat
kubectl rollout restart deployment/celery-worker -n <namespace>
kubectl rollout restart deployment/celery-beat -n <namespace>

# If maxmemory was hit and wrong eviction policy is in place, flush stale keys
# (only safe for Celery result backend data, NOT broker queue data)
docker compose exec redis redis-cli --scan --pattern "celery-task-meta-*" \
  | xargs docker compose exec -T redis redis-cli del
```

To verify workers reconnected and are processing:

```bash
docker compose exec web python -c "
from app.tasks.celery_app import celery_app
inspect = celery_app.control.inspect()
print('Active workers:', inspect.active())
print('Reserved tasks:', inspect.reserved())
"
```

#### Follow-up

- Set `maxmemory` and `maxmemory-policy allkeys-lru` in Redis config to prevent OOM evictions silently dropping broker messages.
- Add a Redis memory alert at 70 % of `maxmemory`.
- Consider Redis Sentinel or Cluster for HA if Redis is on the critical path.

---

### Scenario 3 — Stuck Celery Jobs and Poison Tasks

#### Symptoms

- Jobs remain `pending` or `started` beyond their normal processing time.
- `docker compose logs worker` shows no recent task execution, repeated failures for one task, or a worker stuck on a long-running task.
- `/api/v1/sla/disputes` resolution notifications are delayed.
- Webhook retries have stopped, or the default queue continues to grow.

#### Triage

```bash
# 1. Check service health and recent task errors
docker compose ps worker beat redis
docker compose logs --since=15m --tail=200 worker

# 2. Confirm workers respond, then inspect active, reserved, and scheduled tasks
docker compose exec worker celery -A app.tasks.celery_app inspect ping
docker compose exec worker celery -A app.tasks.celery_app inspect active
docker compose exec worker celery -A app.tasks.celery_app inspect reserved
docker compose exec worker celery -A app.tasks.celery_app inspect scheduled
docker compose exec worker celery -A app.tasks.celery_app inspect stats

# 3. Check the default Redis queue depth (use the configured queue name if different)
docker compose exec redis redis-cli LLEN celery
```

For jobs tracked by the application, use the authorized Jobs API rather than
querying or editing the database directly:

- Jobs endpoints require engineer authorization; cancellation requires admin
  authorization.
- `GET /api/v1/jobs?status=pending&limit=100` and
  `GET /api/v1/jobs?status=started&limit=100` list candidate jobs.
- `GET /api/v1/jobs/{job_id}` shows the job record and its Celery task ID.
  `GET /api/v1/jobs/{job_id}/progress` provides progress details.
- Compare `created_at`, `started_at`, and `updated_at` against that task's
  normal runtime. A `pending` job alone does not prove a worker is stuck.

The inspection output and job details can contain task arguments, payloads, and
errors. Keep them in the approved incident channel and redact secrets and
personal data before sharing.

#### Mitigation

1. Identify whether the delay is broker/worker availability, a long-running
   task, or repeated failure of the same task. Check the traceback and any
   corresponding job record before changing state.
2. Resolve the underlying dependency or input problem first. Do not retry a
   task while its cause remains; application tasks may repeat side effects.
3. For an eligible tracked job, an engineer can call
   `POST /api/v1/jobs/{job_id}/retry`. The API accepts only `failure` or
   `revoked` jobs and enforces that job's retry limit (default: 3). The retry
   re-enqueues the saved job payload and records an audit event. Confirm the
   payload is safe to replay before using it.
4. To suppress a known task that should not run again, prefer the application's
   `DELETE /api/v1/jobs/{job_id}` for a tracked job (admin authorization
   required). For a task without a job record, use a targeted Celery revoke only
   when its task ID is known and suppression is approved:

   ```bash
   docker compose exec worker celery -A app.tasks.celery_app control revoke <celery-task-id>
   ```

   Revocation prevents a worker from starting a task it has not begun; it does
   not terminate a task already executing. Do not use `terminate=True` or
   `SIGKILL` as routine remediation.
5. If a worker is genuinely unresponsive after collecting diagnostics, restart
   the affected worker. In a scaled deployment, use the platform's controls to
   target only the affected instance; `docker compose restart worker` restarts
   the Compose worker service:

   ```bash
   docker compose restart worker
   ```

   `task_acks_late=True` means work from a worker that exits unexpectedly may
   be delivered again. Confirm the task is safe to execute more than once.
   Restart or scale beat only when its scheduling process is the identified
   problem; run exactly one beat instance.

#### Poison-message handling

This deployment does not configure a general Celery dead-letter queue. The
webhook dead-letter state is application-managed and applies only to webhook
deliveries; it is not a holding queue for arbitrary Celery messages.

- If a repeatedly failing task has an inspectable task ID, use its logs and
  related job or delivery record to find the cause. Correct the cause, then use
  the authorized retry/replay path for that record, or revoke that specific
  task when it must not run.
- For a malformed message that cannot be inspected or tied to a task ID, stop
  and escalate to the broker/service owner for an approved, message-preserving
  quarantine and recovery plan. Do not edit Redis keys or remove messages by
  hand.
- Never run `celery purge` to clear one poison message: it discards all queued
  work, including unrelated jobs. Any queue-wide discard requires incident
  commander approval, a documented impact assessment, and a recovery plan.

#### Verification

- `inspect ping` returns at least one responding worker; active/reserved task
  output is consistent with expected workload.
- The affected job progresses to `success` or a reviewed terminal state, and
  its progress/error details agree with the worker logs.
- Queue depth is stable or decreasing, and the same task is not repeatedly
  failing or being redelivered.
- Confirm affected scheduled tasks continue to run; check beat logs if the
  incident involved scheduling.

#### Follow-up

- Record the task ID, job/delivery ID, cause, action, and verification results
  in the incident record. Redact credentials and sensitive payload data.
- Investigate the underlying cause (for example, an external API timeout,
  database contention, or invalid task input) and add a focused alert or test
  if the failure mode can recur.

---

### Scenario 4 — Webhook Dead-Letter Deliveries

#### Symptoms

- The application has accumulated webhook deliveries in its `dead_letter`
  state.
- Consumer systems report missing or delayed events.
- `docker compose logs worker` shows repeated `HTTPStatusError` (4xx/5xx from the target endpoint) or `httpx.ConnectError`.

#### Triage

Use the admin-authorized API to inspect dead-letter records for the affected
webhook: `GET /api/v1/webhooks/{webhook_id}/dead-letter-deliveries?limit=50`.
Review the error, response status, attempt count, and timestamp alongside
`docker compose logs --since=15m --tail=200 worker`. Check target endpoint
health and credentials through approved channels; avoid verbose requests that
could expose authorization headers or signed payloads in logs.

#### Mitigation

Correct the receiver, network, or webhook configuration issue first. An
administrator can then replay one reviewed delivery with
`POST /api/v1/webhooks/{webhook_id}/deliveries/{delivery_id}/replay`. Replay
resets its delivery attempt/error state and dispatches it immediately; confirm
the consumer can safely handle a repeated event, and avoid bulk replay until
the first replay has been verified.

#### Verification

- The replay request succeeds and the delivery is no longer listed as
  dead-lettered.
- Worker logs and the receiver confirm the expected delivery; if it fails
  again, inspect the new delivery error before attempting another replay.

#### Follow-up

- Alert on growth of webhook deliveries in the application's dead-letter
  state, and review the retry/backoff configuration in `webhook_tasks.py`.

---

### Scenario 5 — Contract Adapter / Soroban Integration Down

#### Symptoms

- `POST /api/v1/payments` or SLA settlement calls return `500` or `502`.
- Logs show `stellar_sdk` exceptions: `ConnectionError`, `BadResponseError`, or `TransactionSubmissionFailed`.
- SLA outcomes are computed but the on-chain settlement step fails.
- When `CONTRACT_EXECUTION_MODE=contract`, the entire settlement path is blocked.

#### Triage

```bash
# 1. Verify the configured Stellar network and execution mode
docker compose exec web env | grep -E 'CONTRACT_EXECUTION_MODE|STELLAR_NETWORK'

# 2. Test Stellar Horizon connectivity
docker compose exec web python -c "
from stellar_sdk import Server
s = Server(horizon_url='https://horizon-testnet.stellar.org')  # or mainnet
print(s.root().call())
"

# 3. Check the Stellar network status
# Testnet:  https://dashboard.stellar.org
# Mainnet:  https://dashboard.stellar.org (toggle network)

# 4. Verify the pool account is funded (testnet)
docker compose exec web python -c "
from stellar_sdk import Server
import os
s = Server(horizon_url='https://horizon-testnet.stellar.org')
acct = s.accounts().account_id(os.environ['STELLAR_POOL_SECRET_KEY'][:56]).call()  # uses public key prefix
print('Balances:', acct['balances'])
"

# 5. Look for contract-specific errors
docker compose logs web | grep -i "stellar\|soroban\|contract\|payment"
```

#### Mitigation

```bash
# Immediate: fall back to local adapter to unblock SLA processing
# In .env or environment:
#   CONTRACT_EXECUTION_MODE=local
# Then restart:
docker compose restart web worker

# On Kubernetes:
kubectl set env deployment/apexchainx-backend CONTRACT_EXECUTION_MODE=local -n <namespace>

# If the pool account is unfunded (testnet):
docker compose exec web python -c "
from stellar_sdk import Keypair
from stellar_sdk.exceptions import NotFoundError
import requests, os
kp = Keypair.from_secret(os.environ['STELLAR_POOL_SECRET_KEY'])
requests.get(f'https://friendbot.stellar.org?addr={kp.public_key}')
print('Funded:', kp.public_key)
"

# Once Stellar / Soroban is confirmed healthy, re-enable contract mode:
# CONTRACT_EXECUTION_MODE=contract
# Restart services, then replay any failed settlement tasks.
```

#### Follow-up

- Add a synthetic monitor that pings Horizon and alerts if latency exceeds 5 s or response is non-200.
- Set up an automated fallback so the app automatically degrades to `local` mode when Horizon is unreachable.
- Review error handling in the Soroban adapter to ensure partial failures are retried rather than silently dropped.

---

### Scenario 6 — Secret Leak

#### Symptoms

- A secret (JWT key, Stellar private key, database password, API token) has been committed to the repository, logged in plaintext, or exposed via an API response.
- A git-secrets, truffleHog, or Semgrep scan flags a secret in the codebase.
- An external party reports a credential exposed in a public channel.

#### Triage

```bash
# 1. Identify the exact secret(s) and where they appear
git log --all --full-history -- '*.env' '*.key' '*.pem'
git log -p --all -S '<partial-secret-string>' | head -100

# 2. Determine whether the secret is currently live / in use
# Check if the committed value matches the value currently in .env / secrets manager

# 3. Check if the repo is public and for how long the secret was exposed
git log --oneline | head -20   # estimate exposure window

# 4. Scan for the secret in logs and exported data
docker compose logs web worker | grep -i "secret\|token\|password\|key"
```

#### Mitigation — Immediate (within minutes)

> These steps must be completed **before** any other work. Speed matters.

```bash
# Step 1: Rotate the leaked secret immediately
# --- JWT secret ---
# Generate a new secret and update .env / secrets manager
openssl rand -hex 32   # new JWT_SECRET_KEY

# --- Stellar private key ---
# Generate a new keypair and fund it; revoke the old key by removing trust
# from any contracts or operations that referenced it

# --- Database password ---
# Change the password in Postgres and update all services
docker compose exec postgres psql -U postgres -c \
  "ALTER USER apexchainx PASSWORD '<new-strong-password>';"

# --- Third-party API token ---
# Revoke in the provider's dashboard immediately; re-issue a new token

# Step 2: Restart all services with the new secret
docker compose restart web worker beat

# Step 3: Invalidate all outstanding JWT sessions (force re-login)
# If using token families, increment the family version or flush the token store
docker compose exec web python -c "
# Adjust to actual token invalidation mechanism
from app.core.settings import get_settings
print('Rotate token_family version or flush token store here')
"
```

#### Mitigation — Repository Cleanup

> Only do this **after** rotating the secret. Rewriting history does not un-expose a secret that has already been seen.

```bash
# Remove the secret from git history using git filter-repo (preferred over BFG)
pip install git-filter-repo
git filter-repo --path-glob '*.env' --invert-paths   # if it was a full env file

# Or redact specific string patterns
git filter-repo --replace-text <(echo '<leaked-secret>==>REDACTED')

# Force-push to all branches (coordinate with team first)
git push origin --force --all
git push origin --force --tags
```

#### Follow-up

- File a private security advisory in the GitHub Security tab.
- Add the secret pattern to `.gitignore`, `pre-commit` hooks, and Semgrep / git-secrets rules.
- Notify any downstream systems that may have cached the old credentials.
- Conduct a post-incident review: how did the secret enter the codebase, and what process change prevents recurrence?
- Consider adopting [GitHub Secret Scanning](https://docs.github.com/en/code-security/secret-scanning) push protection to block commits containing secrets.

---

## Quick-Reference Severity Matrix

| Scenario | Severity | Typical MTTR | Auto-recovers? |
|----------|----------|--------------|----------------|
| PostgreSQL down | P1 – Critical | 5–15 min | No |
| Redis down | P2 – High | 5–10 min | Partial (eager mode) |
| Celery workers stuck | P2 – High | 10–20 min | No |
| Webhook DLQ spike | P3 – Medium | 30–60 min | Partial (retries) |
| Contract adapter down | P2 – High | 5–30 min | Yes (local fallback) |
| Secret leak | P1 – Critical | Immediate rotation + 1–2 hrs cleanup | No |

## Readiness: Celery workers

`/health/readiness` reports `celery_workers`. `warn` means no worker answered a 1 second ping; check the worker process and the broker. The API stays in rotation.
