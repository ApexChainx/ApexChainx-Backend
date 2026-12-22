# ApexChainx API Documentation

Version: 1.0.0

Base URL: `http://localhost:8000` (development) | `https://api.apexchainx.com` (production)

## Table of Contents

- [Authentication](#authentication)
- [Outages](#outages)
- [Root Cause Analysis (RCA)](#root-cause-analysis-rca)
- [SLA Management](#sla-management)
- [Stellar Payments](#stellar-payments)
- [Block Poller](#block-poller)
- [Wallet Management](#wallet-management)
- [Smart Contracts](#smart-contracts)
- [Analytics](#analytics)
- [Reports](#reports)
- [Transaction Indexer](#transaction-indexer)
- [Error Handling](#error-handling)

- [CORS](#cors)
- [API Versioning](#api-versioning)

---

## API Versioning

Every response carries `X-API-Version` (the version this deployment serves) and
`X-Supported-API-Versions` (the range this deployment can serve, oldest first).

Clients may pin a version by sending the `X-API-Version` request header:

| Request header          | Result                                                          |
|-------------------------|-----------------------------------------------------------------|
| absent / empty          | Served as "latest" — no negotiation, fully backwards compatible |
| `1.0.0` (in range)      | Served normally, version echoed back                             |
| `2.0.0` (future)        | `426 Upgrade Required`, `error_code: api_version_unsupported`    |
| `0.9.0` (retired)       | `426 Upgrade Required`, `error_code: api_version_unsupported`    |
| `banana` (unparseable)  | `400 Bad Request`, `error_code: api_version_unsupported`         |

The supported range is configurable through `API_VERSION_MIN_SUPPORTED` and
`API_VERSION_MAX_SUPPORTED`. The deployment refuses to start if `VERSION` falls
outside the advertised range, so a mis-pinned range cannot silently reject every
client.

Rejection responses are RFC 7807 problem documents and repeat the negotiation
metadata so a client can self-correct without a second request:

```json
{
  "type": "https://developer.apexchainx.io/errors/426",
  "title": "Unsupported API Version",
  "status": 426,
  "detail": "API version 2.0.0 is not available on this deployment; ...",
  "error_code": "api_version_unsupported",
  "requested_version": "2.0.0",
  "supported_versions": ["1.0.0", "1.0.0"],
  "current_version": "1.0.0"
}
```

Version negotiation covers routing. For *payload* compatibility, enum query
parameters (`status`, `state`) are documented as forward-compatible: new values
are added only in a new major API version.

---

## Payload Size and Input Guardrails

The API enforces strict limits on request payloads and input data to prevent abuse and ensure system stability:

### Request Body Limits
- **Maximum request body size**: 10 MB for all endpoints
- **Error response**: `413 Payload Too Large` with message "Request body too large. Maximum allowed size is 10485760 bytes."

### File Upload Limits
- **Maximum file upload size**: 10 MB (applies to `/api/v1/outages/import`)
- **Error response**: `413 Payload Too Large` with message "File exceeds 10 MB limit"

### Data Structure Limits
- **Bulk operations**: Maximum 1000 items per bulk request
- **Affected services**: Maximum 100 services per outage
- **Site name**: Maximum 255 characters
- **Description**: Maximum 5000 characters
- **Webhook name**: Maximum 255 characters
- **Webhook URL**: Maximum 2048 characters
- **Webhook events**: Maximum 50 events per webhook

### Validation Behavior
- Oversized inputs are rejected with `400 Bad Request` and descriptive error messages
- File uploads exceeding size limits fail fast during upload
- All limits are configurable via environment variables
- Validation occurs at both middleware and model levels for defense in depth

---

This document mixes current runtime endpoints with some roadmap-style descriptions. For contributor onboarding, use the following status guide first:

- active and routed: `auth`, `audit`, `events`, `jobs`, `outages`, `payments`, `sla`, `sla disputes`, `wallets`, `webhooks`
- strongest current domains: `outages`, `sla`, `audit`, analytics under `/api/v1/sla/*`
- active but lighter-weight domains: `auth`, `payments`, `wallets`
- active but operationally dependent: `jobs`, `webhooks`, `sla disputes`
- not part of the routed runtime: legacy helpers such as `app/services/outage_store.py`

Important:

- if code and this document disagree, treat the router and endpoint modules as source of truth
- some sections below still describe aspirational production behavior; they should not be read as proof that every subfeature is live today

---

## Authentication

All authenticated endpoints require a bearer token in the Authorization header:

```
Authorization: Bearer <token>
```

### POST `/api/v1/auth/login`

Authenticate user and receive access token.

Current status:

- active and routed
- currently backed by the lightweight `AuthStore` service rather than a full external auth provider

**Request Body:**
```json
{
  "email": "user@example.com",
  "password": "[REDACTED - See password policy]"
}
```

> **SECURITY NOTE**: Never use plaintext passwords in documentation, logs, or version control. The example above shows the field structure only. Always use strong, unique passwords meeting the policy requirements (min 8 chars, uppercase, lowercase, digit, special char).

**Response (200 OK):**
```json
{
  "access_token": "[JWT TOKEN - Expires in 3600s]",
  "refresh_token": "[JWT TOKEN - Rotates on use]",
  "token_type": "bearer",
  "expires_in": 3600,
  "user": {
    "id": "user123",
    "email": "user@example.com",
    "role": "engineer",
    "stellar_wallet": "[Stellar Public Key - G...]"
  }
}
```

> **SECURITY NOTE**: Tokens shown above are placeholders for documentation purposes only. Real tokens are cryptographically secure, expire according to configured TTL, and should never be logged or shared. Store tokens securely on the client side (e.g., httpOnly cookies or secure storage). Never commit tokens to version control.

**Rate Limiting & Security:**
- **IP-based Rate Limiting**: Maximum 10 login attempts per IP address within a 5-minute window
- **Account Lockout**: After 5 consecutive failed login attempts, the account is locked for 15 minutes
- **Error Responses**:
  - `429 Too Many Requests`: Rate limit exceeded
  - `401 Unauthorized`: Invalid credentials or account locked
- **Lockout Reset**: Successful login resets the failed attempt counter

### POST `/api/v1/auth/register`

Register new user account.

**Request Body:**
```json
{
  "email": "newuser@example.com",
  "password": "[REDACTED - See password policy]",
  "full_name": "John Doe",
  "role": "engineer"
}
```

> **SECURITY NOTE**: Passwords must meet policy requirements. Never log, store in plaintext, or transmit passwords insecurely. The backend hashes passwords using bcrypt before storage.

**Response (201 Created):**
```json
{
  "id": "user124",
  "email": "newuser@example.com",
  "full_name": "John Doe",
  "role": "engineer",
  "created_at": "2026-01-16T10:00:00Z"
}
```

---

## CORS

The API uses a conservative CORS configuration. By default the server allows the following methods and headers from configured origins:

- Methods: GET, POST, PUT, PATCH, DELETE, OPTIONS
- Allowed request headers: Authorization, X-Correlation-ID, Idempotency-Key, Content-Type, X-Requested-With, X-API-Version
- Exposed response headers: X-Correlation-ID, X-RateLimit-Remaining, X-API-Version, X-Supported-API-Versions

Origins are configured via environment variables and wildcard origins ("*") are rejected on startup for security reasons.

### POST `/api/v1/auth/refresh`

Refresh access token using refresh token.

**Request Body:**
```json
{
  "refresh_token": "[REFRESH TOKEN - Rotates on use]"
}
```

> **SECURITY NOTE**: Refresh tokens rotate on each use. If a refresh token is reused (replay attack), the entire session family is invalidated for security.

**Response (200 OK):**
```json
{
  "access_token": "[JWT TOKEN - Rotated]",
  "refresh_token": "[JWT TOKEN - New rotation]",
  "token_type": "bearer",
  "expires_in": 3600,
  "user": {
    "id": "user123",
    "email": "user@example.com",
    "role": "engineer",
    "stellar_wallet": "[Stellar Public Key - G...]"
  }
}
```

**Rate Limiting & Security:**
- Same IP-based rate limiting as login (10 requests per 5-minute window)
- Account lockout also applies to refresh attempts for locked accounts
- Returns `429 Too Many Requests` when rate limit exceeded

---

## Outages

Current status:

- active and strongest current domain
- primary bridge for SLA execution and payout generation

### GET `/api/v1/outages`

List all outages with optional filtering.

**Query Parameters:**
- `status` (optional): Filter by status (`active`, `resolved`, `investigating`)
- `severity` (optional): Filter by severity (`critical`, `high`, `medium`, `low`)
- `start_date` (optional): Filter from date (ISO 8601)
- `end_date` (optional): Filter to date (ISO 8601)
- `site_name` (optional): Filter by site name
- `limit` (optional, default=50): Number of results
- `offset` (optional, default=0): Pagination offset

**Example Request:**
```
GET /api/v1/outages?severity=critical&status=active&limit=10
```

**Response (200 OK):**
```json
{
  "total": 45,
  "limit": 10,
  "offset": 0,
  "outages": [
    {
      "id": "OUT001",
      "site_name": "Cell Tower Alpha",
      "severity": "critical",
      "status": "active",
      "detected_at": "2026-01-16T09:30:00Z",
      "description": "Total signal loss",
      "affected_services": ["4G", "5G"],
      "assigned_to": "user123",
      "sla_status": {
        "status": "in_progress",
        "mttr_minutes": null,
        "threshold_minutes": 15,
        "time_remaining_minutes": 12
      }
    }
  ]
}
```

### GET `/api/v1/outages/{outage_id}`

Get detailed information about a specific outage.

**Response (200 OK):**
```json
{
  "id": "OUT001",
  "site_name": "Cell Tower Alpha",
  "site_id": "SITE123",
  "severity": "critical",
  "status": "resolved",
  "detected_at": "2026-01-16T09:30:00Z",
  "resolved_at": "2026-01-16T09:45:00Z",
  "description": "Total signal loss due to power failure",
  "root_cause": "UPS battery failure",
  "affected_services": ["4G", "5G"],
  "affected_subscribers": 1500,
  "assigned_to": "user123",
  "created_by": "system",
  "location": {
    "latitude": 9.082,
    "longitude": 8.675
  },
  "sla_status": {
    "status": "met",
    "mttr_minutes": 15,
    "threshold_minutes": 15,
    "penalty_amount": 0,
    "reward_amount": 750.00,
    "performance_rating": "good",
    "payment_type": "reward",
    "smart_contract_invoked": true,
    "contract_tx_hash": "abc123..."
  },
  "stellar_payment": {
    "transaction_hash": "def456...",
    "amount": 750.00,
    "asset_code": "USDC",
    "from_address": "GPOOL...",
    "to_address": "GOPS...",
    "status": "confirmed",
    "created_at": "2026-01-16T09:46:00Z",
    "confirmed_at": "2026-01-16T09:46:05Z"
  },
  "timeline": [
    {
      "timestamp": "2026-01-16T09:30:00Z",
      "event": "Outage detected",
      "user": "system"
    },
    {
      "timestamp": "2026-01-16T09:32:00Z",
      "event": "Assigned to engineer",
      "user": "admin"
    },
    {
      "timestamp": "2026-01-16T09:45:00Z",
      "event": "Outage resolved",
      "user": "user123"
    }
  ]
}
```

### POST `/api/v1/outages`

Create a new outage record.

**Request Body:**
```json
{
  "site_name": "Cell Tower Beta",
  "site_id": "SITE456",
  "severity": "high",
  "description": "Intermittent service degradation",
  "affected_services": ["4G"],
  "affected_subscribers": 500,
  "location": {
    "latitude": 9.082,
    "longitude": 8.675
  },
  "assigned_to": "user123"
}
```

**Response (201 Created):**
```json
{
  "id": "OUT002",
  "site_name": "Cell Tower Beta",
  "status": "active",
  "detected_at": "2026-01-16T10:15:00Z",
  "message": "Outage created successfully"
}
```

### PUT `/api/v1/outages/{outage_id}`

Update an existing outage.

**Request Body:**
```json
{
  "status": "resolved",
  "resolved_at": "2026-01-16T10:40:00Z",
  "root_cause": "Fiber cut",
  "resolution_notes": "Fiber repaired, services restored"
}
```

**Response (200 OK):**
```json
{
  "id": "OUT002",
  "status": "resolved",
  "message": "Outage updated successfully",
  "sla_triggered": true
}
```

---

## SLA Management

Current status:

- active and strongest current domain
- analytics endpoints under `/api/v1/sla/analytics/*` and `/api/v1/sla/performance/aggregation` are live
- runtime can execute through local adapter mode or the contract bridge depending on config

### GET `/api/v1/sla/status/{outage_id}`

Get real-time SLA status for an outage.

**Response (200 OK):**
```json
{
  "outage_id": "OUT001",
  "status": "violated",
  "mttr_minutes": 25,
  "threshold_minutes": 15,
  "severity": "critical",
  "penalty_amount": 1000.00,
  "reward_amount": 0,
  "performance_rating": "poor",
  "payment_type": "penalty",
  "smart_contract_invoked": true,
  "contract_tx_hash": "abc123...",
  "payment_executed": true,
  "payment_tx_hash": "def456..."
}
```

### POST `/api/v1/sla/calculate`

Calculate SLA for a resolved outage (triggers smart contract).

**Request Body:**
```json
{
  "outage_id": "OUT001"
}
```

**Response (200 OK):**
```json
{
  "outage_id": "OUT001",
  "sla_result": {
    "status": "violated",
    "mttr_minutes": 25,
    "threshold_minutes": 15,
    "amount": -1000.00,
    "payment_type": "penalty"
  },
  "contract_invocation": {
    "tx_hash": "abc123...",
    "status": "confirmed",
    "gas_cost_xlm": 0.001
  }
}
```

### POST `/api/v1/sla/execute-payment`

Execute payment based on SLA result.

**Request Body:**
```json
{
  "outage_id": "OUT001",
  "operator_wallet": "GOPER...",
  "ops_team_wallet": "GOPS..."
}
```

**Response (200 OK):**
```json
{
  "payment": {
    "transaction_hash": "def456...",
    "amount": 1000.00,
    "from": "GOPER...",
    "to": "GPOOL...",
    "asset": "USDC",
    "status": "pending"
  },
  "estimated_confirmation": "2026-01-16T10:45:05Z"
}
```

### GET `/api/v1/sla/configs`

Get current SLA configurations.

**Response (200 OK):**
```json
{
  "critical": {
    "threshold_minutes": 15,
    "penalty_per_minute": 100.00,
    "reward_base": 750.00
  },
  "high": {
    "threshold_minutes": 30,
    "penalty_per_minute": 50.00,
    "reward_base": 750.00
  },
  "medium": {
    "threshold_minutes": 60,
    "penalty_per_minute": 25.00,
    "reward_base": 750.00
  },
  "low": {
    "threshold_minutes": 120,
    "penalty_per_minute": 10.00,
    "reward_base": 600.00
  }
}
```

---

## Stellar Payments

### POST `/api/v1/payments/process-sla`

Process SLA-based payment for a resolved outage.

**Request Body:**
```json
{
  "outage_id": "OUT001"
}
```

**Response (200 OK):**
```json
{
  "outage_id": "OUT001",
  "sla_result": {
    "status": "met",
    "amount": 1500.00,
    "payment_type": "reward"
  },
  "payment": {
    "transaction_hash": "xyz789...",
    "amount": 1500.00,
    "from": "GPOOL...",
    "to": "GOPS...",
    "asset": "USDC",
    "status": "confirmed"
  }
}
```

### GET `/api/v1/payments`

The payment ledger. This is the settlement view of a transaction: it carries the
``outage_id``/``sla_result_id`` that triggered the payment, the retry counter,
and the status the settlement state machine is in.

**Query Parameters:**
- `page` (optional, default=1), `page_size` (optional, default=20, max=100) — offset pagination
- `cursor`, `limit` (optional) — cursor pagination; `cursor` overrides `page`/`page_size`
- `status`, `type`, `outage_id` (optional) — exact-match filters
- `date_from`, `date_to` (optional) — inclusive range; a `date_from` after `date_to` returns 400
- `sort_by` (`created_at` | `amount` | `status`), `sort_dir` (`asc` | `desc`)

**Response (200 OK):**
```json
{
  "items": [
    {
      "id": "pay_8f14e45fceea",
      "transaction_hash": "simulated-4b2f...",
      "type": "reward",
      "amount": 1500,
      "asset_code": "USDC",
      "from_address": "SYSTEM_POOL",
      "to_address": "OUTAGE_SETTLEMENT",
      "status": "confirmed",
      "outage_id": "OUT001",
      "sla_result_id": 12,
      "created_at": "2026-01-16T09:46:00Z",
      "confirmed_at": "2026-01-16T09:46:05Z",
      "retry_count": 0
    }
  ],
  "total": 120,
  "page": 1,
  "page_size": 20
}
```

### GET `/api/v1/payments/{transaction_id}`

One payment by id. `GET /api/v1/payments/{transaction_id}/history` returns the
reconcile/retry audit trail, and `/reconciliation-history` returns it with the
actor and previous/new status fields resolved.

> On-chain transactions that were not triggered by an SLA settlement are not in
> this view. They are in the transaction index — see
> [Transaction Indexer](#transaction-indexer-txindexer) below.

---

## Transaction Indexer (TxIndexer)

TxIndexer walks the Stellar Horizon payment stream and stores what it sees in
the ledger of record (`payment_transactions`, unique on `transaction_hash`).
The routes below are the read side of that ingest; the write side is described in
[docs/TX_INDEXER.md](TX_INDEXER.md).

Both routes require an engineer or admin bearer token and are documented in the
generated OpenAPI document (`/openapi.json`, Swagger UI at `/docs`).

### GET `/api/v1/indexer/transactions`

List indexed transactions, newest first. All filters combine with AND.

**Query Parameters:**

| Parameter | Type | Default | Notes |
|-----------|------|---------|-------|
| `transaction_hash` | 64 hex chars | — | Exact hash lookup (normalized to lower case) |
| `account` | string (max 69) | — | Matches `from_address` **or** `to_address` |
| `asset_code` | string (max 12) | — | `USDC`, `XLM`, ... (normalized to upper case) |
| `status` | string (max 32) | — | Indexed rows are always `confirmed` |
| `type` | string (max 32) | — | Horizon operation type, e.g. `payment` |
| `created_after` | ISO-8601 timestamp | — | Inclusive lower bound on ledger close time |
| `created_before` | ISO-8601 timestamp | — | Inclusive upper bound; `created_after` after it returns 422 |
| `limit` | integer 1-200 | 50 | Rows per page |
| `cursor` | opaque string | — | `next_cursor` from the previous page; overrides `offset` |
| `offset` | integer ≥ 0 | 0 | Rows to skip (ignored when `cursor` is sent) |

**Response (200 OK):**
```json
{
  "items": [
    {
      "id": "idx_9c1f4f2f0f5b4a1d8c3e2b7a6d5c4b3a2f1e0d9c8b7a6f5e4d3c2b1a0f9e8d7c",
      "transaction_hash": "9c1f4f2f0f5b4a1d8c3e2b7a6d5c4b3a2f1e0d9c8b7a6f5e4d3c2b1a0f9e8d7c",
      "type": "payment",
      "amount": 150000000,
      "asset_code": "USDC",
      "from_address": "GAAAA...",
      "to_address": "GBBBB...",
      "status": "confirmed",
      "created_at": "2026-10-20T12:00:00Z",
      "confirmed_at": "2026-10-20T12:00:05Z"
    }
  ],
  "next_cursor": "eyJpZCI6ICJpZHhfLi4uIiwgInYiOiAiMjAyNi0xMC0yMFQxMjowMDowMCswMDowMCJ9",
  "has_more": true
}
```

Pagination is cursor based: pass `next_cursor` back as `cursor` until
`has_more` is `false`. The cursor is a keyset over `(created_at, id)`, so rows
written while a client pages cannot shift or duplicate results. An unreadable
cursor returns `422 Invalid cursor`.

`amount` is an integer in **stroops** (1 unit = 10⁷ stroops), matching the
ledger column and the payments API.

Filters are validated against an allow-list before any query runs: a hash must
be 64 hexadecimal characters (any case, normalized to lower case), an asset
code 1-12 alphanumerics (normalized to upper case), status/type lower snake_case
tokens, and an account at most 69 characters drawn from letters, digits, `_`,
`*` and `:`. Anything else — including quotes, semicolons, comment markers or
control characters — returns `422` with a message naming the offending field
rather than an empty result set.

### GET `/api/v1/indexer/transactions/{transaction_hash}`

One indexed transaction by hash. Returns `404` when the indexer has not stored
that hash — either the transaction is not a payment, or the ingest cursor has
not reached it yet.

**Response (404):**
```json
{
  "type": "https://developer.apexchainx.io/errors/404",
  "title": "Not Found",
  "status": 404,
  "detail": "Indexed transaction not found",
  "error_code": "not_found"
}
```

### GET `/api/v1/block-poller/status`

Return the most recent Stellar block poller checkpoint. Requires the
`engineer` role. The endpoint reads the cached summary from Redis and does not
contact Horizon or PostgreSQL.

**Response (200 OK):**
```json
{
  "enabled": true,
  "cursor": "51234567",
  "last_poll_at": "2026-10-20T15:30:00+00:00",
  "last_ledger_sequence": 51234567,
  "ledgers_processed": 3,
  "transactions_scanned": 42,
  "payments_confirmed": 2,
  "cache_hits": 1,
  "cache_misses": 2,
  "error": null
}
```

See [BLOCK_POLLER.md](BLOCK_POLLER.md) for configuration, metrics and
operational behaviour.

---

## Block Poller

The block poller settles the payments that are still waiting for their
confirmation on the Stellar network. Its health endpoint answers the
question an operator actually has: *is the poller keeping up?*

### GET `/api/v1/block-poller/health`

**Authentication:** none — the endpoint exposes aggregate numbers only, so a
monitoring system can scrape it without credentials. No payment ids and no
transaction hashes are returned.

**Response (200 OK):**
```json
{
  "status": "ok",
  "components": {
    "block_poller.backlog": {
      "status": "ok",
      "pending_payments": 3,
      "oldest_pending_age_seconds": 12.4,
      "max_pending_age_seconds": 300
    }
  },
  "timestamp": "2026-01-01T00:00:00+00:00"
}
```

| Field | Meaning |
| --- | --- |
| `status` | `ok`, `warn` or `down` |
| `pending_payments` | Payments that are still waiting for their confirmation |
| `oldest_pending_age_seconds` | How long the oldest pending payment has been waiting (`null` when there is none) |
| `max_pending_age_seconds` | The age above which the backlog is reported as degraded |

**Status codes:**

| Code | When |
| --- | --- |
| `200` | The poller is healthy (`ok`) or degraded (`warn`) |
| `503` | The poller's own bookkeeping cannot be read (`down`) |

A backlog that is not draining -- a payment that was submitted long ago and
is still `pending` -- is reported as `warn` rather than `down`, so a
partially degraded poller does not take the instance out of the load
balancer rotation.

---

## Wallet Management

### POST `/api/v1/wallets/create`

Create a new Stellar wallet for a user.

**Request Body:**
```json
{
  "user_id": "user123"
}
```

**Response (201 Created):**
```json
{
  "user_id": "user123",
  "public_key": "GXXX...",
  "created_at": "2026-01-16T10:00:00Z",
  "funded": false,
  "message": "Wallet created. Please fund with at least 1 XLM to activate."
}
```

**⚠️ Security Note:** Private keys are NEVER returned via API. Users must manage their own keys via wallet apps (Freighter, Albedo).

**Response (409 Conflict):** a user has exactly one wallet. If one is already
registered — including when a concurrent request wins the race for the unique
constraint — the create answers 409 and echoes the wallet that already exists, so
a client retry proceeds with that address instead of creating a second row:
```json
{
  "type": "https://developer.apexchainx.io/errors/409",
  "title": "wallet_already_exists",
  "status": 409,
  "detail": "Wallet 7 already registered for user 'user123' at address 'GXXX...'.",
  "error_code": "wallet_already_exists",
  "correlation_id": "…",
  "fields": {
    "wallet_id": "7",
    "user_id": "user123",
    "public_key": "GXXX..."
  }
}
```

### GET `/api/v1/wallets/{user_id}`

Get wallet details for a user.

**Query Parameters:**
- `refresh` (optional, default=false): Force a live re-fetch instead of returning cached data

**Response (200 OK):**
```json
{
  "user_id": "user123",
  "public_key": "[Stellar Public Key - G...]",
  "created_at": "2026-01-16T10:00:00Z",
  "last_updated": "2026-01-16T11:00:00Z",
  "funded": true,
  "active": true,
  "trustline_ready": true,
  "cached_at": "2026-01-16T11:00:00Z",
  "cache_status": "fresh"
}
```

> **Cache Behavior (BE-033)**: Wallet endpoints return cache metadata to help frontend make informed polling decisions:
> - `cache_status`: "fresh" (within TTL), "stale" (exceeded TTL), or "live" (just refreshed)
> - `cached_at`: Timestamp when data was last cached
> - Default TTL: 60 seconds (configurable via `WALLET_CACHE_TTL_SECONDS`)
> - Use `refresh=true` to force a live re-fetch

### GET `/api/v1/wallets/{address}/balance`

Get balance for a Stellar address.

**Response (200 OK):**
```json
{
  "address": "[Stellar Public Key - G...]",
  "balances": {
    "XLM": {
      "balance": "1000.0000000",
      "asset_type": "native"
    },
    "USDC": {
      "balance": "5000.0000000",
      "asset_type": "credit_alphanum4",
      "asset_code": "USDC",
      "asset_issuer": "[USDC Issuer - G...]"
    }
  },
  "last_updated": "2026-01-16T11:05:00Z",
  "cache_status": "fresh",
  "cache_ttl_seconds": 45,
  "cached_at": "2026-01-16T11:05:00Z"
}
```

---

## Analytics

### GET `/api/v1/analytics/mttr`

Get MTTR statistics.

**Query Parameters:**
- `start_date`: Start date (ISO 8601)
- `end_date`: End date (ISO 8601)
- `severity` (optional): Filter by severity
- `group_by` (optional): Group by (`site`, `severity`, `day`, `week`)

**Response (200 OK):**
```json
{
  "period": {
    "start": "2026-01-01T00:00:00Z",
    "end": "2026-01-16T23:59:59Z"
  },
  "overall": {
    "average_mttr_minutes": 28.5,
    "median_mttr_minutes": 22.0,
    "total_outages": 145,
    "sla_compliance_rate": 78.5
  },
  "by_severity": {
    "critical": {
      "average_mttr": 18.2,
      "count": 12,
      "sla_met": 9,
      "sla_violated": 3
    },
    "high": {
      "average_mttr": 25.8,
      "count": 35,
      "sla_met": 28,
      "sla_violated": 7
    }
  }
}
```

### GET `/api/v1/analytics/payments`

Get payment analytics.

**Query Parameters:**
- `start_date`: Start date
- `end_date`: End date
- `group_by` (optional, default=day): Group by period

**Response (200 OK):**
```json
{
  "period": {
    "start": "2026-01-01T00:00:00Z",
    "end": "2026-01-16T23:59:59Z"
  },
  "summary": {
    "total_penalties": 15000.00,
    "total_rewards": 22500.00,
    "net_amount": 7500.00,
    "transaction_count": 145,
    "average_transaction_amount": 258.62
  },
  "trends": [
    {
      "date": "2026-01-15",
      "penalties": 1000.00,
      "rewards": 1500.00,
      "net": 500.00,
      "count": 8
    },
    {
      "date": "2026-01-16",
      "penalties": 1500.00,
      "rewards": 2000.00,
      "net": 500.00,
      "count": 10
    }
  ]
}
```

---

## Transaction Indexer

### GET `/api/v1/indexer/transactions`

Search the transactions the indexer has stored. Requires an engineer role.

| Parameter | Type | Rules |
| --- | --- | --- |
| `transaction_hash` | string | 64 hex characters |
| `account` | string | valid Stellar public key; matches sender or recipient |
| `asset_code` | string | 1-12 alphanumerics, case-insensitive |
| `status` | string | `pending`, `confirmed` or `failed` |
| `type` | string | lowercase label, e.g. `payment` |
| `outage_id` | string | `^[A-Za-z0-9_-]{1,64}$` |
| `min_amount` / `max_amount` | integer | stroops, `min <= max` |
| `created_after` / `created_before` | ISO-8601 | `after <= before` |
| `sort_by` | string | `created_at` (default), `confirmed_at`, `amount`, `status` |
| `sort_dir` | string | `asc` or `desc` (default) |
| `limit` | integer | 1-200, default 50 |

```http
GET /api/v1/indexer/transactions?account=GABC...&status=confirmed&sort_by=amount&sort_dir=desc&limit=20
```

```json
[
  {
    "id": "txidx_3b550f2cac6f4a778d7cf",
    "transaction_hash": "3b550f2cac6f...",
    "type": "payment",
    "amount": 3000,
    "asset_code": "USDC",
    "from_address": "GABC...",
    "to_address": "GDEF...",
    "status": "confirmed",
    "outage_id": null,
    "created_at": "2026-10-20T11:50:00+00:00",
    "confirmed_at": "2026-10-20T11:50:02+00:00"
  }
]
```

Invalid filters return `422` with the reason and never reach the database, e.g.
sort keys outside the whitelist, non-hex hashes, malformed Stellar accounts or
an inverted amount/time window. See
[TX_INDEXER.md](TX_INDEXER.md#query-path-hardening-716).

### GET `/api/v1/indexer/health`

Probe for the TxIndexer ingest loop. Reads the worker's Redis heartbeat and
pings the ledger database. See [TX_INDEXER.md](TX_INDEXER.md#health-probe-714)
for the full status contract.

**Response 200 — healthy**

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

**Response 200 — degraded** (`status` is `degraded`, `reason` is one of
`no_successful_run`, `last_run_failed`, `stale`)

```json
{
  "status": "degraded",
  "reason": "last_run_failed",
  "consecutive_failures": 3,
  "last_error": "horizon payments fetch (cursor=start) failed after 4 attempt(s): 503",
  "lag_seconds": 900.0
}
```

**Response 503 — down** (ledger database unreachable)

```json
{
  "status": "down",
  "reason": "database_unreachable",
  "components": {
    "database": {"status": "down", "details": {"error": "OperationalError: down"}},
    "state_store": {"status": "empty", "details": {}}
  }
}
```

---

## Error Handling

### Error Response Format

All errors follow this structure:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Invalid outage severity level",
    "details": {
      "field": "severity",
      "allowed_values": ["critical", "high", "medium", "low"]
    },
    "timestamp": "2026-01-16T10:30:00Z"
  }
}
```

### Common Error Codes

| Status Code | Error Code | Description |
|-------------|------------|-------------|
| 400 | `VALIDATION_ERROR` | Invalid request data |
| 401 | `UNAUTHORIZED` | Missing or invalid authentication |
| 403 | `FORBIDDEN` | Insufficient permissions |
| 404 | `NOT_FOUND` | Resource not found |
| 409 | `CONFLICT` | Resource conflict (e.g., duplicate) |
| 422 | `UNPROCESSABLE_ENTITY` | Valid syntax but semantic errors |
| 429 | `RATE_LIMIT_EXCEEDED` | Too many requests |
| 500 | `INTERNAL_SERVER_ERROR` | Server error |
| 503 | `SERVICE_UNAVAILABLE` | Service temporarily unavailable |

### Stellar-Specific Errors

| Error Code | Description | Solution |
|------------|-------------|----------|
| `STELLAR_INSUFFICIENT_BALANCE` | Not enough XLM/USDC | Fund account |
| `STELLAR_NO_TRUSTLINE` | USDC trustline not established | Create trustline |
| `STELLAR_TRANSACTION_FAILED` | Transaction failed on network | Check Stellar Explorer for details |
| `STELLAR_CONTRACT_ERROR` | Smart contract execution failed | Review contract parameters |
| `STELLAR_TIMEOUT` | Transaction confirmation timeout | Resubmit transaction |

---

## Rate Limiting

API requests are rate-limited to prevent abuse:

- **Authenticated requests**: 100 requests per minute
- **Unauthenticated requests**: 20 requests per minute
- **Payment operations**: 10 requests per minute

Rate limit headers are included in responses:

```
X-RateLimit-Limit: 100
X-RateLimit-Remaining: 95
X-RateLimit-Reset: 1705405200
```

### Limiter failure behaviour

The limiter (`app/core/rate_limiter.py`) degrades instead of failing closed:

- Transient Redis errors are retried up to 3 times with exponential backoff
  (50 ms, then 100 ms) before the fallback path takes over.
- Once Redis is deemed unavailable the circuit stays open for 30 seconds, so a
  failing Redis is not hammered on every request.
- With a database session the persistent attempt ledger remains authoritative;
  without one the in-memory limiter enforces the same limits.
- Every retry and fallback logs the structured fields `rate_limiter_key`,
  `backend`, `error_type` and `attempt`.
- `check_or_raise(key)` raises `RateLimitError` (carrying the offending `key`)
  when a caller is over its limit, so endpoints can answer HTTP `429`.

---

## Pagination

List endpoints support pagination:

**Request:**
```
GET /api/v1/outages?limit=20&offset=40
```

**Response includes:**
```json
{
  "total": 145,
  "limit": 20,
  "offset": 40,
  "has_more": true,
  "next": 60,
  "results": [...]
}
```

Offset-based list responses use a consistent metadata contract:

- `total` — number of matching rows, or `null` when the endpoint was asked to
  skip the count.
- `limit` — maximum rows requested in this page.
- `offset` — number of matching rows skipped before this page.
- `next` — offset of the next page, or `null` when this is the last page.
- `has_more` — whether another page exists.

Endpoints that predate this contract keep their existing `page`, `page_size`,
`returned`, `items`, `keys`, or `sessions` fields for backwards compatibility.
Cursor-based endpoints continue to use `next_cursor`/`has_more`; callers must
not mix the two pagination modes in one request.

Cacheable GET and HEAD responses may include a weak `ETag`. Clients can send
that value back as `If-None-Match` (or `*` when they already hold a cached copy)
to receive `304 Not Modified` with an empty body. ETags are not emitted for
non-2xx responses, streaming responses, configured excluded paths, or responses
marked `no-store`, `no-cache`, or `private`.

---

## Webhooks

APEXCHAINX can send webhooks for important events:

### Deleting a Webhook

`DELETE /api/v1/webhooks/{webhook_id}` is a **soft delete**: the registration is
retained as a tombstone so its delivery history stays auditable, `deleted_at` is
reported in the response, and the row disappears from `GET /api/v1/webhooks`
unless `include_deleted=true` is passed. `GET /api/v1/webhooks/{id}` and its
`/deliveries` history remain reachable. See
[WEBHOOK_INTEGRATION.md](WEBHOOK_INTEGRATION.md#deleting-a-webhook).

### Webhook Events

- `outage.created`
- `outage.resolved`
- `outage.assigned`
- `sla.calculated`
- `payment.completed`
- `payment.failed`

### Webhook Payload

```json
{
  "event": "payment.completed",
  "timestamp": "2026-01-16T10:30:00Z",
  "data": {
    "outage_id": "OUT001",
    "transaction_hash": "abc123...",
    "amount": 1500.00,
    "type": "reward"
  }
}
```

Configure webhooks in the admin panel or via API.

### Webhook Registration Limits

Registration is capped so that one admin session cannot multiply every emitted
event by an unbounded number of outbound HTTPS requests:

| Setting | Default | Behaviour |
|---------|---------|-----------|
| `MAX_WEBHOOKS_PER_ACCOUNT` | `50` | `POST /api/v1/webhooks` returns `409 Conflict` with the cap in the message once this many webhooks are registered. `0` disables the cap. |
| `WEBHOOK_FANOUT_WARN_THRESHOLD` | `200` | When the total number of event subscriptions across all webhooks exceeds this, creation and event-subscription updates log a warning and increment `webhook.fanout.threshold_exceeded`. Not enforced — per-dispatch concurrency stays bounded by `WEBHOOK_MAX_CONCURRENT_DISPATCHES`. |

`409` response body:

```json
{
  "detail": "Webhook limit reached: 50 webhooks are already registered and MAX_WEBHOOKS_PER_ACCOUNT is 50. Delete an unused webhook before creating another."
}
```

---

## Testing

### Swagger UI

Interactive API documentation available at:
```
http://localhost:8000/docs
```

### Postman Collection

Download our Postman collection:[WIP]
```
https://github.com/OpSoll/apexchainx-be/blob/main/postman/ApexChainx-API.json
```

---

For more information, visit our [GitHub repository](https://github.com/OpSoll/apexchainx-be)

---

## Correlation ID

Every request receives an `X-Correlation-ID` response header. To trace a specific request across logs, include the same value as a request header — otherwise the backend generates one automatically.

```http
GET /api/v1/outages
X-Correlation-ID: 550e8400-e29b-41d4-a716-446655440000
```

---

## Pagination

Endpoints that return lists accept `limit` and `offset` query parameters:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | integer | 50 | Maximum records per page |
| `offset` | integer | 0 | Number of records to skip |

Responses include `total`, `limit`, and `offset` fields for cursor reconstruction.

---

## SLA Dispute Endpoints

### POST `/api/v1/sla/disputes`

File a dispute against a computed SLA outcome.

**Request Body:**
```json
{
  "outage_id": "OUT001",
  "sla_result_id": "SLA001",
  "reason": "MTTR measurement started before engineer was notified"
}
```

**Response (201 Created):**
```json
{
  "dispute_id": "DIS001",
  "status": "open",
  "created_at": "2026-01-16T10:00:00Z"
}
```

### GET `/api/v1/sla/disputes`

List all filed disputes. Supports `status`, `limit`, and `offset` query parameters.

**Query Parameters:**
- `status` (optional): `open`, `resolved`, `rejected`
- `limit` (optional, default=50)
- `offset` (optional, default=0)

### GET `/api/v1/sla/disputes/{dispute_id}`

Retrieve a single dispute by ID. Returns full dispute record including resolution notes if resolved.

---

## Audit Endpoints

### GET `/api/v1/audit`

Return the immutable audit event log. All state-changing operations across outages, SLA, payments, and disputes are recorded here.

**Query Parameters:**
- `correlation_id` (optional): filter by correlation ID
- `event_type` (optional): filter by event type
- `start` / `end` (optional): ISO 8601 date range
- `limit` / `offset` (optional): pagination

---

## Jobs Endpoints

### Job state model

Job records carry one closed set of statuses; the API never reports a value
outside it. Celery task states are mapped at the API boundary as follows:

| Celery state | Job status reported | Notes |
|--------------|---------------------|-------|
| `PENDING`    | `pending`           | Waiting for a worker (unknown task IDs also surface as PENDING). |
| `STARTED`    | `started`           | Task is executing on a worker. |
| `RETRY`      | `started`           | A retried task is awaiting/running its next attempt; `retry_count` and `last_retried_at` carry the retry distinction. |
| `SUCCESS`    | `success`           | Terminal. |
| `FAILURE`    | `failure`           | Terminal. `error` holds the failure message. |
| `REVOKED`    | `revoked`           | Terminal — cancelled via `DELETE /api/v1/jobs/{id}`. |

Any Celery state outside this table is not passed through: the job keeps its
last stored status and the deviation is logged.

### GET `/api/v1/jobs`

List background job records. Each entry reflects a Celery task with retry state, status, and scheduling metadata.

### GET `/api/v1/jobs/{job_id}`

Retrieve a single job record by ID including last attempt timestamp and error detail.

---

## Rate Limiting

Auth endpoints enforce per-user rate limiting. After `AUTH_MAX_FAILED_ATTEMPTS` consecutive failures within `AUTH_RATE_LIMIT_WINDOW_SECONDS`, the account is locked for `AUTH_LOCKOUT_DURATION_MINUTES` minutes.

Locked accounts return `429 Too Many Requests` with a `Retry-After` header.

---

## Input Validation Limits Reference

| Setting | Default | Description |
|---------|---------|-------------|
| `MAX_REQUEST_BODY_SIZE_BYTES` | 10485760 | 10 MB max body |
| `MAX_BULK_OUTAGES_COUNT` | 1000 | Bulk import cap |
| `MAX_AFFECTED_SERVICES_COUNT` | 100 | Services per outage |
| `MAX_DESCRIPTION_LENGTH` | 5000 | Outage description |
| `MAX_WEBHOOK_EVENTS_COUNT` | 50 | Events per webhook |

---

## SLA Analytics Endpoints

### GET `/api/v1/sla/analytics/dashboard`

Returns aggregated SLA performance metrics:
- total outages evaluated
- violation rate
- average MTTR
- total penalties and rewards issued

### GET `/api/v1/sla/analytics/trends`

Returns SLA performance over a rolling time window. Supports:
- `window` — `7d`, `30d`, `90d` (default `30d`)
- `granularity` — `day`, `week` (default `day`)

### GET `/api/v1/sla/performance/aggregation`

Aggregates SLA outcomes grouped by severity, region, or service. Useful for identifying systemic underperformance patterns.

---

## Wallet Endpoints

### POST `/api/v1/wallets`

Register a Stellar wallet address for an entity.

```json
{
  "entity_id": "ORG001",
  "address": "GOPS..."
}
```

Private keys are never accepted or stored by this endpoint.

### GET `/api/v1/wallets/{entity_id}`

Retrieve the registered wallet address for an entity. Returns the public key only.

---

## Health Endpoints

### GET `/health/liveness`

Returns `200 OK` when the process is alive. Used by container orchestration to detect crashes.

### GET `/health/readiness`

Returns `200 OK` when the application can serve traffic (database reachable, config loaded). Returns `503 Service Unavailable` otherwise.

### GET `/health`

Legacy compatibility check. Returns `{"status": "ok"}`.

---

## Export Endpoints

### GET `/api/v1/sla/export`

Export SLA records in CSV or JSON format.

**Query Parameters:**
- `format` — `csv` or `json` (required)
- `start` / `end` — ISO 8601 date range (optional)
- `status` — filter by SLA status (optional)

**Response**: File download with appropriate `Content-Type` header (`text/csv` or `application/json`).

---

## Snapshot Endpoints

### GET `/api/v1/sla/snapshots`

Returns point-in-time SLA performance snapshots. Each snapshot captures the state of all active outages and their SLA status at a given moment.

**Query Parameters:**
- `at` — ISO 8601 timestamp for the snapshot (optional, defaults to now)

---

## Authentication Endpoints

### POST `/api/v1/auth/login`

Authenticate and receive a JWT access token.

```json
{
  "username": "operator@example.com",
  "password": "your-password"
}
```

Returns:
```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "expires_in": 3600
}
```

### POST `/api/v1/auth/register`

Register a new user account.

```json
{
  "username": "operator@example.com",
  "password": "secure-password-min-12-chars"
}
```

Returns `201 Created` with the new user record (excluding password).

### POST `/api/v1/auth/refresh`

Exchange a valid refresh token for a new access token.

```json
{
  "refresh_token": "eyJ..."
}
```

Implements token family rotation — a reused refresh token invalidates the entire token family.

### POST `/api/v1/auth/logout`

Invalidate the current session. Accepts the access token in the `Authorization: Bearer` header. All tokens in the same token family are revoked.

---

## API Key Authentication (Service-to-Service)

Service-to-service callers can authenticate using an API key instead of a JWT bearer token. This is intended for automated systems, background jobs, and trusted integrations that need access to the API without a user session.

### Obtaining an API Key

API keys are created by administrators via the management endpoint:

#### POST `/api/v1/api-keys`

Create a new API key. Requires `admin` role.

**Request Body:**
```json
{
  "name": "ci-cd-pipeline",
  "scopes": ["outages:read", "sla:read"],
  "expires_at": "2027-01-01T00:00:00Z"
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `name` | string | no | Human-readable label for the key |
| `scopes` | array[string] | no | Permission scopes (default: `[]`) |
| `expires_at` | datetime | no | Optional expiration timestamp (ISO 8601) |

**Response (201 Created):**
```json
{
  "id": "uuid-...",
  "name": "ci-cd-pipeline",
  "raw_key": "ak_<base64url-32-byte>",
  "message": "Store this key securely. It will not be shown again."
}
```

> **⚠️ IMPORTANT**: The `raw_key` value is returned **only once** at creation time. Store it immediately in a secure secret manager. If lost, revoke the key and create a new one.

### Authenticating with an API Key

Include the API key in the `X-Api-Key` header on any request:

```
X-Api-Key: ak_<base64url-32-byte>
```

The key is hashed (SHA-256) before storage and the raw material is never persisted. Revoked or expired keys return `401 Unauthorized`.

### Listing API Keys

#### GET `/api/v1/api-keys`

List all API keys (raw key material is never exposed). Requires `admin` role.

**Response (200 OK):**
```json
{
  "keys": [
    {
      "id": "uuid-...",
      "name": "ci-cd-pipeline",
      "scopes": ["outages:read", "sla:read"],
      "expires_at": "2027-01-01T00:00:00Z",
      "revoked_at": null,
      "created_at": "2026-07-28T12:00:00Z",
      "created_by": "admin@example.com"
    }
  ]
}
```

### Revoking an API Key

#### DELETE `/api/v1/api-keys/{key_id}`

Revoke an API key immediately. Requires `admin` role.

**Response (200 OK):**
```json
{
  "message": "API key revoked successfully"
}
```

Once revoked, the key will be rejected on all subsequent requests.

### Scope-Based Authorization

When an API key includes scopes, endpoints protected with `require_scope()` will enforce that the key's scopes contain the required value.

| Scope | Description |
|-------|-------------|
| `outages:read` | Read outage data |
| `outages:write` | Create and update outages |
| `sla:read` | Read SLA results |
| `sla:write` | Compute and manage SLA |
| `payments:read` | Read payment history |
| `payments:write` | Execute payments |
| `webhooks:read` | List webhooks |
| `webhooks:write` | Create and manage webhooks |
| `admin:full` | Full administrative access |

### Actor Tracking in Audit Logs

Requests authenticated via API key are recorded in audit logs with `actor_id` set to `service:<key_id>` to distinguish them from user-authenticated actions (which use the user's ID).

---

## Outage Bulk Import

### POST `/api/v1/outages/import`

Import multiple outage records in a single request. Maximum `MAX_BULK_OUTAGES_COUNT` records per request (default 1000).

```json
{
  "outages": [
    { "site_name": "DC-West", "severity": "high", "services_affected": ["billing"] },
    { "site_name": "DC-East", "severity": "medium", "services_affected": ["api"] }
  ]
}
```

---

## Outage Search

### GET `/api/v1/outages/search`

Full-text and filter-based outage search.

**Query Parameters:**
- `q` — keyword search across site name, description
- `severity` — `low`, `medium`, `high`, `critical`
- `status` — `open`, `resolved`
- `start` / `end` — date range for `created_at`
- `limit` / `offset` — pagination

---

## SLA Bulk Recompute

### POST `/api/v1/sla/bulk-recompute`

Trigger recomputation of SLA outcomes for a batch of outages. Useful after changing SLA policy thresholds.

```json
{
  "outage_ids": ["OUT001", "OUT002", "OUT003"]
}
```

Returns a summary of updated records and any computation errors.

---

## Common Error Codes

| HTTP Status | Meaning |
|------------|---------|
| `400 Bad Request` | Malformed request body or invalid parameters |
| `401 Unauthorized` | Missing or invalid JWT token |
| `403 Forbidden` | Valid token but insufficient permissions |
| `404 Not Found` | Resource does not exist |
| `409 Conflict` | Duplicate resource or idempotency conflict |
| `413 Payload Too Large` | Request body exceeds size limit |
| `422 Unprocessable Entity` | Pydantic validation failure |
| `429 Too Many Requests` | Rate limit exceeded |
| `503 Service Unavailable` | Database or external dependency unreachable |

---

## Request Headers

| Header | Required | Description |
|--------|----------|-------------|
| `Content-Type: application/json` | Yes (POST/PUT) | Required for all request bodies |
| `Authorization: Bearer {token}` | Yes (protected routes) | JWT access token |
| `X-Api-Key` | No (alternative auth) | API key for service-to-service auth (see [API Key Authentication](#api-key-authentication-service-to-service)) |
| `X-Correlation-ID` | No | Optional; generated if absent |

---

## API Versioning

All routes are prefixed with `/api/v1`. The version prefix is configurable via `API_V1_PREFIX` but must start with `/`. Future breaking changes will be introduced under `/api/v2` without removing `/api/v1`.

See [API_VERSIONING.md](API_VERSIONING.md) for the full versioning and deprecation policy: what counts as a breaking change, the 90-day deprecation lifecycle, response headers, and verification steps.

---

## OpenAPI / Swagger

The full interactive API specification is available at `/docs` (Swagger UI) and `/redoc` (ReDoc) when the server is running. The raw OpenAPI JSON is served at `/openapi.json`.

---

## SLA Result Schema

A resolved SLA record contains:

| Field | Type | Description |
|-------|------|-------------|
| `id` | UUID | Unique SLA record identifier |
| `outage_id` | string | Linked outage |
| `mttr_minutes` | integer | Computed resolution time |
| `threshold_minutes` | integer | Policy threshold at computation time |
| `outcome` | enum | `penalty` or `reward` |
| `amount` | decimal | Payment amount in USDC |
| `policy_version` | string | Policy version used |
| `is_latest` | boolean | True for most recent result per outage |
| `computed_at` | datetime | When SLA was evaluated |

---

## Outage Record Schema

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | Unique outage identifier |
| `site_name` | string | Affected site or location |
| `severity` | enum | `low`, `medium`, `high`, `critical` |
| `services_affected` | array | List of affected service names |
| `status` | enum | `open` or `resolved` |
| `mttr_minutes` | integer | Set on resolution |
| `created_at` | datetime | Outage start timestamp |
| `resolved_at` | datetime | Resolution timestamp |
| `correlation_id` | UUID | Originating request correlation ID |

---

## SLA Payment Trigger

### POST `/api/v1/payments/process-sla`

Manually trigger an SLA payment for a resolved outage. Normally called automatically after SLA evaluation. Use this endpoint to retry a failed payment.

```json
{
  "outage_id": "OUT001",
  "operator_wallet": "GOPER...",
  "ops_team_wallet": "GOPS..."
}
```

### GET `/api/v1/payments/history`

Get payment transaction history.

**Query Parameters:**
- `start_date` / `end_date` (optional): date range filter
- `type` (optional): `penalty`, `reward`, `manual`
- `status` (optional): `pending`, `confirmed`, `failed`
- `limit` / `offset`: pagination

---

## Outage Timeline Events

Each outage maintains an ordered timeline of events. Timeline entries are appended at each state change and are immutable. The `schema_version` field on each event enables forward-compatible parsing.

**Event types in the timeline:**
- `created` — outage record first persisted
- `updated` — metadata change
- `escalated` — severity changed upward
- `resolved` — outage closed with MTTR
- `sla_evaluated` — SLA outcome computed
- `payment_triggered` — Stellar payment initiated

---

## Idempotency Keys

For operations that trigger payments or SLA evaluations, include an `X-Idempotency-Key` header to prevent duplicate processing on network retries:

```http
POST /api/v1/sla/calculate
X-Idempotency-Key: a1b2c3d4-e5f6-7890-abcd-ef1234567890
Content-Type: application/json
```

If the same key is received within the deduplication window, the original response is returned without re-executing the operation.

---

## Bulk Operations

### POST `/api/v1/sla/disputes/bulk-resolve`

Resolve multiple disputes in a single request.

```json
{
  "dispute_ids": ["DIS001", "DIS002"],
  "resolution": "accepted",
  "notes": "MTTR recalculated after log review confirmed engineer notification delay"
}
```

---

## SLA Resolve Endpoint

### POST `/api/v1/outages/{outage_id}/resolve`

Resolve an open outage and trigger SLA evaluation.

```json
{
  "mttr_minutes": 95,
  "resolved_at": "2026-06-14T11:44:50Z",
  "resolution_notes": "Root cause identified and patched"
}
```

This operation atomically resolves the outage, computes the SLA outcome, persists the SLA record, emits audit events, and optionally triggers a Stellar payment.

---

## SLA Calculate Endpoint

### POST `/api/v1/sla/calculate`

Compute an SLA outcome without persisting it. Useful for previewing the outcome before committing.

```json
{
  "outage_id": "OUT001",
  "mttr_minutes": 95,
  "severity": "high"
}
```

Returns the computed outcome and amount without writing to the database.

---

## SLA Status Endpoint

### GET `/api/v1/sla/status/{outage_id}`

Retrieve the latest SLA result for a given outage. Returns `404` if the outage has not been resolved yet.

Response includes `outcome`, `amount`, `policy_version`, `is_latest`, and `computed_at`.

---

## SLA Execute Payment

### POST `/api/v1/sla/execute-payment`

Manually execute the Stellar payment for an already-computed SLA result.

```json
{
  "sla_result_id": "SLA001"
}
```

Returns the payment record. Idempotent — returns existing payment if already executed.

---

## Outage Create Endpoint

### POST `/api/v1/outages`

Create a new outage record.

```json
{
  "site_name": "DC-West",
  "severity": "high",
  "services_affected": ["billing", "api"],
  "description": "Complete network failure at primary router"
}
```

Returns the created outage with a generated `id` and `created_at` timestamp.

---

## Outage Update Endpoint

### PUT `/api/v1/outages/{outage_id}`

Update an open outage's metadata. Resolved outages cannot be updated.

```json
{
  "severity": "critical",
  "services_affected": ["billing", "api", "auth"],
  "description": "Updated: affecting 3 services after further investigation"
}
```

---

## Outage Get Endpoint

### GET `/api/v1/outages/{outage_id}`

Retrieve a single outage by ID. Returns full record including timeline events and latest SLA result if resolved.

### GET `/api/v1/outages`

List all outages. Supports pagination via `limit` and `offset`. Default sort is `created_at` descending.

---

## SLA Dispute Resolve Endpoint

### POST `/api/v1/sla/disputes/{dispute_id}/resolve`

Close an open dispute.

```json
{
  "resolution": "accepted",
  "notes": "Reviewed engineer call logs — notification delay confirmed"
}
```

`resolution` values: `accepted` (outcome overturned), `rejected` (original outcome upheld).

Emits a `dispute.resolved` audit event and a `dispute.resolved` webhook.

---

## Wallet Balance Endpoint

### GET `/api/v1/wallets/{address}/balance`

Query the live USDC balance of a Stellar wallet address. This calls Horizon directly and returns the current ledger state.

Response:
```json
{
  "address": "GOPS...",
  "usdc_balance": "1234.50",
  "xlm_balance": "10.00",
  "network": "testnet"
}
```

---

## Webhook List Endpoint

### GET `/api/v1/webhooks`

Paginated list of registered webhooks. Query parameters: `is_active`, `name`
(case-insensitive substring), `page` (1-indexed, default 1), `page_size`
(default 20, max 100).

```json
{
  "items": [{"id": "3f1b...-...", "name": "outage-webhook", "schema_version": "1"}],
  "total": 45,
  "page": 1,
  "page_size": 20,
  "returned": 1,
  "has_more": true
}
```

`total` is the count of rows matching the filters; `has_more` is `false` on the
last page, so no extra request is needed to detect the end. Ordering is
`created_at` descending with the id as tie-breaker. Secrets are never included.
The body was a bare array before #554 — read `items` instead of iterating the
response directly.

---

## Webhook Update Endpoint

### PATCH `/api/v1/webhooks/{webhook_id}`

Update a registered webhook's URL, events, secret, or status.

```json
{
  "url": "https://new-endpoint.example.com/hooks",
  "status": "active"
}
```

Only provided fields are updated. Re-enabling a disabled webhook resets the failure counter.

---

## Outage RCA Endpoint

### POST `/api/v1/outages/{outage_id}/rca`

Attach a root cause analysis to a resolved outage.

```json
{
  "root_cause": "Misconfigured BGP route caused traffic blackholing",
  "contributing_factors": ["scheduled maintenance overlap", "incomplete runbook"],
  "remediation": "BGP config reviewed and hardened; runbook updated"
}
```

---

## Events

The `EventListener` is an in-process, topic-based event bus.  It records every
processed event in an append-only in-memory history and fans events out to
subscribers registered per topic (or the `*` wildcard).

### GET `/api/v1/events/health`

Health snapshot for the event bus.  The snapshot is computed from memory only —
it never touches the database, Redis, or the network — so it is safe to use from
a liveness probe.

```json
{
  "status": "ok",
  "total_events": 42,
  "topic_count": 3
}
```

| Field | Type | Description |
| --- | --- | --- |
| `status` | string | Always `"ok"` when the service can serve the request. |
| `total_events` | integer | Number of events held in the in-memory history. |
| `topic_count` | integer | Number of distinct topics seen in the history. |

---

## Outage Import Validation

The bulk import endpoint (`POST /api/v1/outages/import`) validates each record before persisting any. If any record fails validation, the entire batch is rejected with a `422` response listing all field errors per record index. Partial imports are not supported.
