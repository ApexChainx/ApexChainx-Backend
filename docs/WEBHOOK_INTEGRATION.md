# Webhook Integration Guide

## Overview

Webhooks enable real-time event delivery with built-in security and versioning support. This guide covers signature verification, timestamp validation, and forward-compatible event handling.

## Authentication & Signature Verification

### Signature Headers

Each webhook delivery includes explicit signature versioning metadata:

```
X-Webhook-Signature: sha256={hex_digest}
X-Webhook-Signature-Version: 2
X-Webhook-Timestamp: 2026-04-29T14:30:45.123456
X-Webhook-Delivery-ID: 6cb39f3c-bf7b-4e02-a313-a5ecaf8df5f4
```

Always read the version header and branch on it. An unknown version must be
rejected, not assumed to behave like the version you know.

### Current Signature Version (v2): timestamped HMAC-SHA256

**Algorithm:**
- Compute: `HMAC-SHA256(secret_key, "{X-Webhook-Timestamp}." + payload_json)`
- Output: Hex-encoded digest string
- Envelope: `sha256={hex_digest_value}`

The timestamp is inside the signed input (#538). A captured delivery re-sent later
carries the original timestamp, so it either fails verification outright or falls
outside your skew window — a replay is no longer indistinguishable from a fresh
event.

**Verification Example (Python):**

```python
import hmac
import hashlib
from datetime import datetime, timezone

MAX_SKEW_SECONDS = 300  # 5 minutes


def verify_webhook(
    request_body: str,
    signature_header: str,
    secret: str,
    timestamp_header: str,
    max_skew_seconds: int = MAX_SKEW_SECONDS,
) -> bool:
    """Verify a v2 (timestamped) webhook signature and its freshness."""
    provided_signature = signature_header.removeprefix("sha256=")

    # 1. Freshness: a stale or unparseable timestamp is rejected outright.
    sent_at = datetime.fromisoformat(timestamp_header)
    if sent_at.tzinfo is None:
        sent_at = sent_at.replace(tzinfo=timezone.utc)
    if abs((datetime.now(timezone.utc) - sent_at).total_seconds()) > max_skew_seconds:
        return False

    # 2. Signature over "{timestamp}.{payload}".
    expected_signature = hmac.new(
        secret.encode(), f"{timestamp_header}.{request_body}".encode(), hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(expected_signature, provided_signature)
```

**Verification Example (Node.js):**

```javascript
const crypto = require('crypto');

const MAX_SKEW_SECONDS = 300;

function verifyWebhook(requestBody, signatureHeader, secret, timestampHeader) {
  // Extract hex digest
  const providedSignature = signatureHeader.replace('sha256=', '');

  // Freshness first.
  const sentAt = Date.parse(timestampHeader);
  if (Number.isNaN(sentAt)) return false;
  if (Math.abs(Date.now() - sentAt) / 1000 > MAX_SKEW_SECONDS) return false;

  // Signature over "{timestamp}.{payload}".
  const expectedSignature = crypto
    .createHmac('sha256', secret)
    .update(`${timestampHeader}.${requestBody}`)
    .digest('hex');

  return crypto.timingSafeEqual(
    Buffer.from(expectedSignature),
    Buffer.from(providedSignature)
  );
}
```

The backend ships the same helpers in `app/services/webhook_signing.py`:
`verify_signature(secret, payload, signature, version, timestamp)` checks the
digest, `is_timestamp_fresh(timestamp, max_skew_seconds)` checks the window, and
`verify_delivery_signature(...)` does both.

### Legacy Signature Version (v1): payload-only HMAC-SHA256

Still emitted when a delivery is pinned to version 1 — a stored delivery keeps its
original `signature_version` across retries, so deliveries created before this
change continue to verify as v1.

- Compute: `HMAC-SHA256(secret_key, payload_json)`

v1 remains verifiable so no consumer breaks during rollout, but **it offers no
replay protection**: the same signed bytes replay indistinguishably. If you receive
v1, deduplicate on the payload timestamp or delivery id, and move to v2.

### Choosing a skew window

Freshness bounds the replay window; it cannot close it. Pick a window larger than
your clock skew plus processing lag, and deduplicate on the payload timestamp
regardless. The backend's own helpers default to 5 minutes; the window is yours to
choose as the receiver. Retries are re-stamped with a fresh
`X-Webhook-Timestamp`, so a legitimate retry is never rejected as stale.

## Timestamp Validation Semantics

### Timestamp Specification

- **Location**: Top-level `timestamp` field in JSON payload
- **Format**: ISO 8601 with microseconds: `2026-04-29T14:30:45.123456`
- **Timezone**: UTC (Zulu time implied)
- **Immutability**: Identical across all retry attempts and signature versions
- **Duration**: Captured when event is triggered, not when delivery is attempted

This is the *event* clock. The separate `X-Webhook-Timestamp` header is the
*attempt* clock: it is re-stamped on every retry, and under v2 it is the value
covered by the signature. Deduplicate on the payload timestamp (or a delivery id),
never on the header.

### Timestamp Usage Patterns

#### 1. Idempotency Support

Detect and deduplicate retried deliveries using webhook_id + timestamp combination:

```python
# Database unique constraint or application logic
@unique
class DeliveredWebhookRecord:
    webhook_id: UUID
    timestamp: datetime
    event_type: str
    payload_hash: str
```

**Benefit**: If a webhook is retried due to network failure or crash recovery, receivers can identify and skip duplicates using timestamp + webhook_id.

#### 2. Freshness Validation (required for v2)

Reject deliveries whose `X-Webhook-Timestamp` is outside a time window. Under v2
this is not optional hardening: it is half of what makes a replay detectable, and
it is checked before the signature is trusted.

```python
from datetime import datetime, timedelta


def validate_webhook_freshness(
    webhook_timestamp: str,
    max_age_seconds: int = 3600,  # 1 hour grace period
) -> bool:
    """Check if webhook is within acceptable age window."""
    event_time = datetime.fromisoformat(webhook_timestamp)
    current_time = datetime.utcnow()
    age = (current_time - event_time).total_seconds()

    if age > max_age_seconds:
        # Log and reject as suspicious/stale
        return False
    if age < 0:
        # Clock skew or future event
        return False

    return True
```

**Recommended Windows**:
- Minimum: -5 seconds (account for receiver clock skew)
- Maximum: 1-24 hours (depends on application requirements)

#### 3. Audit Trails & Reconciliation

Correlate event occurrence time with delivery/processing time:

```python
def audit_webhook_delivery(delivery_record):
    """Create audit trail with timing information."""
    event_occurred = parse_iso8601(delivery_record["timestamp"])
    delivery_attempted = delivery_record["created_at"]
    delivery_succeeded = delivery_record["delivered_at"]

    latency_seconds = (delivery_attempted - event_occurred).total_seconds()
    processing_time = (delivery_succeeded - delivery_attempted).total_seconds()

    audit_log(
        {
            "event_type": delivery_record["event"],
            "event_occurred": event_occurred,
            "latency": latency_seconds,
            "processing_time": processing_time,
            "delivered": delivery_succeeded is not None,
        }
    )
```

## Signature Version Evolution

The explicit `X-Webhook-Signature-Version` header enables safe algorithm evolution:

### Forward Compatibility Strategy

1. **New Algorithm Rollout** (e.g., EdDSA to replace SHA256):
   - Deploy new signer generating both old (v1) and new (v2) signatures in parallel
   - Receivers see: `X-Webhook-Signature-Version: 2` + new header with v2 signature
   - Old receivers ignore headers they don't recognize (backward compatible)
   - New receivers validate v2 signatures

2. **Graceful Deprecation**:
   ```
   Phase 1: Deploy dual-signing (v1 + v2)
   Phase 2: Monitor adoption of v2 signature validation
   Phase 3: After 6+ months, deprecate v1 signing
   Phase 4: Remove v1 code after consumers migrate
   ```

3. **Version Migration Example** (the v1 → v2 change actually shipped in #538):
   ```python
   def sign_payload(secret: str, payload: str, version: int = 2, timestamp: str | None = None) -> tuple[str, int, str]:
       if version == 1:
           return sign_payload_v1(secret, payload), version, timestamp or ""
       if version == 2:
           ts = timestamp or datetime.now(UTC).isoformat()
           return sign_payload_v2(secret, payload, ts), version, ts
       raise ValueError(f"Unsupported signature version: {version}")
   ```
   Each delivery stores the version it was signed with (`signature_version` on the
   delivery row), so a retry of an old delivery keeps verifying as v1 while new
   deliveries are v2. Retiring v1 is a follow-up: drop
   `sign_payload_v1`/`verify_signature_v1` and the `version == 1` branches once no
   stored delivery predates the cut-over.

## Trace Context Propagation

Each webhook delivery includes a W3C `traceparent` header for distributed tracing:

```
traceparent: 00-{trace_id}-{span_id}-01
```

- **trace_id**: Derived from the request's correlation ID (UUID with hyphens removed, padded to 32 hex chars if needed)
- **span_id**: Random 8-byte hex string generated per-delivery attempt
- **version**: Always `00`
- **trace-flags**: Always `01` (sampled)

This enables end-to-end request tracing across systems. Receivers can propagate the `traceparent` header to downstream services for full distributed trace visibility.

## Webhook Delivery Contract

### Delivery identity and retries

`X-Webhook-Delivery-ID` is a stable UUID for one stored delivery and is reused
for every retry. Delivery is at least once: a receiver may see the same ID more
than once if a request reached it but the sender did not receive or persist the
response. Consumers should deduplicate processing by this ID. A delivery is
claimed in the database before sending; a process crash after the claim leaves
it in `sending` rather than automatically replaying an ambiguous request.

### Request Format

All webhook requests use:
- **Method**: POST
- **Content-Type**: application/json
- **Timeout**: 10 seconds
- **Retries**: 3 exponential backoff attempts (30s, 120s, 600s base with jitter)

### Payload Structure

```json
{
  "schema_version": "1",
  "event": "sla.violation",
  "timestamp": "2026-04-29T14:30:45.123456",
  "data": {
    "device_id": "dev-123",
    "outage_id": "out-456",
    "severity": "high",
    "sla_violated": true
  }
}
```

### Response Contract

- **Success**: HTTP 2xx response (body ignored)
- **Transient Failure**: HTTP 5xx → retry scheduled
- **Permanent Failure**: HTTP 4xx → dead-lettered for audit
- **Timeout**: No response in 10s → retry scheduled
- **Max Retries**: 3 total attempts, then dead-letter

## Security Best Practices

1. **Secret Management**:
   - Generate cryptographically random secrets (≥32 bytes)
   - Store on receiver side in secure configuration
   - Rotate periodically (webhook `secret_version` tracks rotations)

2. **Signature Verification**:
   - Always verify signature before processing payload
   - Use constant-time comparison (timing-attack resistant)
   - Log verification failures for security audits

3. **Timestamp Validation**:
   - Validate timestamp freshness (optional but recommended)
   - Use for idempotency deduplication (required for safe retries)
   - Log discrepancies > 1 hour for investigation

4. **Network Security**:
   - Use HTTPS endpoints (enforce in production)
   - Consider mutual TLS for high-security environments
   - Monitor webhook delivery success rates and latencies

## Operational Considerations

### Dead-Letter Queue & Replay

Deliveries that fail after all retries are marked as `dead_letter` status:

```python
# Query dead-lettered webhooks for auditing
GET /webhooks/{webhook_id}/deliveries?status=dead_letter

# Manually replay a failed delivery after investigation/fix
POST /webhooks/{webhook_id}/deliveries/{delivery_id}/replay
```

### Monitoring

Track these metrics:
- Delivery success rate (by event type)
- Retry rate and backoff effectiveness
- Average delivery latency
- Dead-letter rate (indicator of persistent problems)

### Event Listener Observability

Every domain event is fanned out by the **event listener**
(`app/services/event_listener.py`). It resolves the subscribers of the event
and reports what it did, so the fan-out can be watched without reading logs.

**Prometheus series** (exposed by `GET /api/v1/metrics/prometheus`, tagged with
the domain event):

| Series | Meaning |
| --- | --- |
| `event_listener_resolution_total` | Subscriptions that were resolved |
| `event_listener_resolution_duration_seconds` | How long a resolution took (histogram) |
| `event_listener_subscribers` | Subscribers a resolution returned (gauge) |
| `event_listener_dispatch_total` | Deliveries the listener handed to the delivery pipeline |
| `event_listener_subscriber_skipped_total` | Subscribers that did not receive the event, tagged with the reason |
| `event_listener_error_total` | Failures, tagged with the stage they happened in |

**Structured log lines.** The listener logs through
`app/services/event_listener_logging.py`, so every line carries a stable
`event_name` next to the domain event it is about:

| `event_name` | Emitted when |
| --- | --- |
| `event_listener.resolve_started` | The listener started resolving the subscribers |
| `event_listener.resolve_completed` | The subscribers were resolved (with the count and the duration) |
| `event_listener.resolve_failed` | The subscribers could not be resolved |
| `event_listener.dispatch_completed` | The deliveries were handed over |
| `event_listener.subscriber_skipped` | A subscriber did not receive the event |

The correlation id is attached by the shared structured logger, so a line can
always be tied back to the request or task that caused it.

### Timestamp Handling in Receivers

- Parse using ISO 8601 library (don't regex parse)
- Handle microseconds/fractional seconds correctly
- Consider receiver timezone (should normalize to UTC internally)
- Store as UTC datetime (not string) for comparison

### Fan-Out Budget and Subscriber Cache

Every domain event is fanned out by the **event listener**
(`app/services/event_listener.py`), which is the single place that decides
*who* hears about an event and *how often* a subscriber may hear about it.

**Subscriber cache.** The set of subscribers for an event is resolved once and
cached in Redis for `EVENT_LISTENER_CACHE_TTL_SECONDS` (default 15 s). Only the
subscriber *ids* are cached; the rows themselves are re-read from the database
on every hit, so a webhook that was deactivated or deleted stops being
delivered to as soon as the entry expires. Registering, updating or deleting a
webhook drops the cached subscriber lists immediately, so a new registration
receives the very next event.

If Redis is unreachable the cache degrades to "no cache" -- it never fails an
event. After a few consecutive failures it stops talking to Redis for a
cooldown, so an outage does not add a connection timeout to every event.

**Fan-out budget.** The number of events a subscriber receives is not under the
subscriber's control: an outage affecting a hundred devices emits a hundred
`sla.violation` events to the same subscriber. Each subscriber therefore has a
budget of `EVENT_LISTENER_RATE_LIMIT_PER_SUBSCRIBER` events per
`EVENT_LISTENER_RATE_LIMIT_WINDOW_SECONDS` (default 600 per 60 s). The budget
is kept in Redis so every worker enforces the same limit; without Redis it
falls back to an in-process counter.

When a subscriber is over its budget the event is **not** delivered to it, and
the drop is reported:

- the counter `event_listener.rate_limited` is incremented (tagged with the
  event), and
- a warning is logged with `event_name=event_listener_rate_limited`.

The rest of the fan-out continues -- one noisy subscriber never stops the
other subscribers from being told.

## References

- [RFC 5869: HMAC-based Key Derivation Function](https://tools.ietf.org/html/rfc5869)
- [ISO 8601 DateTime Format](https://en.wikipedia.org/wiki/ISO_8601)
- [OWASP: Timing Attack Prevention](https://owasp.org/www-community/attacks/Timing_attack)

## Event Catalogue

| Event Type | Trigger |
|------------|---------|
| `outage.created` | New outage record persisted |
| `outage.updated` | Outage status or metadata changed |
| `outage.resolved` | Outage marked resolved with MTTR |
| `sla.evaluated` | SLA outcome computed after outage resolution |
| `sla.violation` | SLA threshold breached (penalty triggered) |
| `sla.reward` | SLA met or exceeded (reward triggered) |
| `payment.initiated` | Stellar payment transaction submitted |
| `payment.confirmed` | On-chain confirmation received |
| `payment.failed` | Payment submission failed |
| `dispute.filed` | SLA dispute submitted |
| `dispute.resolved` | SLA dispute closed |

## Registering a Webhook Endpoint

```http
POST /api/v1/webhooks
Content-Type: application/json

{
  "url": "https://your-service.example.com/hooks/apexchainx",
  "events": ["sla.violation", "payment.confirmed"],
  "secret": "your-webhook-secret-min-32-chars"
}
```

Response includes a `webhook_id` used for all future management operations.

## Listing Registered Webhooks

```http
GET /api/v1/webhooks
```

Returns all registered endpoints with their event subscriptions and current status. Secrets are never returned in listing responses.

Query parameters: `is_active`, `name` (case-insensitive substring), `page` (1-indexed), `page_size` (1-100, default 20).

The response is a paginated envelope, so a client can tell the last page from a short one without requesting an extra page (#554):

```json
{
  "items": [
    {
      "id": "3f1b...-...",
      "name": "outage-webhook",
      "url": "https://example.com/webhook",
      "is_active": true,
      "events": ["sla.violation"],
      "max_retries": 3,
      "schema_version": "1",
      "secret_version": 2,
      "last_secret_rotation_at": "2026-01-01T00:00:00+00:00"
    }
  ],
  "total": 45,
  "page": 1,
  "page_size": 20,
  "returned": 20,
  "has_more": true
}
```

Stop paging when `has_more` is `false`. `total` counts the rows matching the active filters. Items are ordered by `created_at` descending, with the webhook id as a tie-breaker, so paging is stable.

## Deleting a Webhook

```http
DELETE /api/v1/webhooks/{webhook_id}
```

Stops all future deliveries and returns `204 No Content`. In-flight deliveries already queued may still complete.

Delete is a **soft delete** (#518). The registration is retained as a tombstone
rather than removed, because deleting the row also cascaded to its deliveries and
destroyed the record of what was sent and what the consumer answered. The
response now carries `deleted_at`, and:

- `GET /api/v1/webhooks` hides soft-deleted webhooks; pass `include_deleted=true`
  to list them.
- `GET /api/v1/webhooks/{id}` still resolves a deleted webhook, and so does
  `GET /api/v1/webhooks/{id}/deliveries`, so history stays auditable.
- `PATCH`, secret rotation, retry and replay against a deleted webhook are
  refused (`409 Conflict` on the mutation endpoints; retry and replay log and
  no-op rather than sending).
- Delete is idempotent — deleting an already-deleted webhook is still `204`.

Tombstones accumulate by design; purge them on whatever schedule your retention
policy calls for.

## Querying Delivery History

```http
GET /api/v1/webhooks/{webhook_id}/deliveries
```

Query parameters:
- `status` — filter by `pending`, `delivered`, `failed`, `dead_letter`
- `limit` — page size (default 50)
- `offset` — pagination offset

Each delivery record includes the event type, attempt count, response code, and timestamps.

## Webhook Idempotency

Each delivery carries a `webhook_id` + `timestamp` pair that is stable across retry attempts. Receivers should persist these pairs and skip processing if already seen:

```python
if db.exists(webhook_id=event["webhook_id"], timestamp=event["timestamp"]):
    return 200  # already processed, acknowledge without re-processing
db.mark_delivered(webhook_id=event["webhook_id"], timestamp=event["timestamp"])
process(event)
```

## Secret Rotation

Rotate a webhook secret without downtime using the `secret_version` field:

1. Generate a new secret
2. `PATCH /api/v1/webhooks/{webhook_id}` with the new secret — the backend stores both old and new for a transition window
3. Update your receiver to accept signatures from either version
4. After all in-flight deliveries using the old secret complete, remove the old secret from your receiver

The `X-Webhook-Signature-Version` header tells receivers which version was used to sign each delivery.

### Grace window retention

`POST /api/v1/webhooks/{webhook_id}/rotate-secret` keeps the outgoing secret
valid for a grace window (`WEBHOOK_SECRET_GRACE_HOURS`, 24h by default) so a
receiver can be updated with zero downtime. The previous secret is retained
**only as a SHA-256 hash** in the webhook's `previous_secrets` history, and only
for that window:

- every rotation first drops history entries whose grace window has already
  closed, then appends the outgoing secret;
- a daily Celery sweep (`app.tasks.webhook_secret_housekeeping.expire_old_secrets`)
  applies the same rule to webhooks that are not being rotated, so a webhook's
  history never outlives its grace windows.

Receivers must be able to accept the old secret for the full grace window after
a rotation; after it closes the old secret is dropped and deliveries signed
with it will be rejected.

---

## Retry Schedule

| Attempt | Delay (base + jitter) |
|---------|----------------------|
| 1st retry | ~30 seconds |
| 2nd retry | ~120 seconds |
| 3rd retry | ~600 seconds |

After 3 failed attempts the delivery is marked `dead_letter`. No further automatic retries occur.

---

## Response Code Handling

| Receiver Response | Action |
|------------------|--------|
| `2xx` | Delivery marked `delivered`, no retry |
| `4xx` | Delivery dead-lettered immediately (permanent failure) |
| `5xx` | Retry scheduled (transient failure) |
| Timeout (>10s) | Retry scheduled |
| Connection error | Retry scheduled |

---

## Testing Your Endpoint Locally

Use [ngrok](https://ngrok.com) or [localtunnel](https://localtunnel.me) to expose a local server during development:

```bash
ngrok http 3000
# Copy the https URL and register it as your webhook endpoint
```

Then trigger an event (e.g., resolve an outage) and verify your receiver logs the delivery.

---

## Payload Size Limits

Webhook payloads from the ApexChainx backend are always well under the 10 MB request body limit. Receiver endpoints should not impose unreasonably low body size limits (recommend accepting at least 64 KB).

---

## HTTPS Requirement

In production, register only `https://` webhook URLs. Plain HTTP endpoints will receive deliveries but expose payload content to network interception. The signature verification provides integrity guarantees but not confidentiality.

---

## Filtering Events by Type

When registering a webhook, specify only the event types you need. Receiving unnecessary events increases delivery load and receiver processing overhead. Use the tightest event filter that covers your use case.

---

## Circuit Breaker

The webhook delivery system includes a per-host circuit breaker to protect downstream services and the database from repeated failed deliveries during systemic outages.

### How It Works

The circuit breaker tracks consecutive failures per target host over a configurable window:

- **CLOSED** (normal): All deliveries proceed.
- **OPEN**: After `WEBHOOK_BREAKER_FAIL_THRESHOLD` consecutive failures within `WEBHOOK_BREAKER_WINDOW_SECONDS`, the breaker opens. New deliveries receive `BREAKER_OPEN` status and are deferred — they do **not** consume retry budget.
- **HALF_OPEN**: After `WEBHOOK_BREAKER_RESET_SECONDS`, the breaker transitions to half-open and allows one probe delivery. If it succeeds, the breaker closes. If it fails, the breaker re-opens.

### Configuration

| Setting | Default | Description |
|---|---|---|
| `WEBHOOK_BREAKER_FAIL_THRESHOLD` | 10 | Consecutive failures before opening |
| `WEBHOOK_BREAKER_WINDOW_SECONDS` | 300 | Time window for failure counting |
| `WEBHOOK_BREAKER_RESET_SECONDS` | 600 | Time before transitioning to half-open |

### Metrics

A `webhook_breaker_state{host="..."}` Prometheus gauge exposes the current breaker state per host:
- `0` = closed
- `1` = half-open
- `2` = open

### Circuit Breaker Status

Deliveries attempted while the breaker is open are marked `BREAKER_OPEN` and skipped. They do not count toward the retry budget. Once the breaker closes, deferred deliveries can be replayed via the existing replay endpoints.

---

## Webhook Status Field

Each webhook registration has a `status` field:

| Status | Meaning |
|--------|---------|
| `active` | Deliveries are being attempted |
| `paused` | Registered but deliveries suspended |
| `disabled` | Disabled after repeated delivery failures |

A webhook is automatically set to `disabled` after exhausting all retries across multiple consecutive events. Re-enable via `PATCH /api/v1/webhooks/{webhook_id}`.

---

## Schema Version Field

Each webhook payload includes a `schema_version` field. Receivers should check this field and handle unknown versions gracefully (log and acknowledge) rather than rejecting the delivery. This ensures forward compatibility as new event data fields are added.

---

## Delivery Latency

Webhook deliveries are processed by Celery workers. In eager mode (`CELERY_TASK_ALWAYS_EAGER=true`), delivery is synchronous and occurs within the API request cycle. In worker mode, delivery occurs within seconds of event emission under normal load. Under high load or worker backlog, delivery may be delayed.

---

## Event Payload: `sla.violation`

```json
{
  "schema_version": "1",
  "event": "sla.violation",
  "webhook_id": "wh-001",
  "timestamp": "2026-06-14T12:00:00.000000",
  "data": {
    "outage_id": "OUT001",
    "mttr_minutes": 95,
    "threshold_minutes": 60,
    "severity": "high",
    "penalty_amount": 500.00,
    "currency": "USDC"
  }
}
```

---

## Event Payload: `payment.confirmed`

```json
{
  "schema_version": "1",
  "event": "payment.confirmed",
  "webhook_id": "wh-001",
  "timestamp": "2026-06-14T12:01:00.000000",
  "data": {
    "payment_id": "pay-001",
    "transaction_hash": "abc123...",
    "amount": 500.00,
    "currency": "USDC",
    "outage_id": "OUT001",
    "confirmed_at": "2026-06-14T12:00:55.000000"
  }
}
```

---

## Event Payload: `outage.resolved`

```json
{
  "schema_version": "1",
  "event": "outage.resolved",
  "webhook_id": "wh-001",
  "timestamp": "2026-06-14T11:45:00.000000",
  "data": {
    "outage_id": "OUT001",
    "site_name": "DC-West",
    "severity": "high",
    "mttr_minutes": 95,
    "resolved_at": "2026-06-14T11:44:50.000000"
  }
}
```

---

## Event Payload: `dispute.filed`

```json
{
  "schema_version": "1",
  "event": "dispute.filed",
  "webhook_id": "wh-001",
  "timestamp": "2026-06-14T13:00:00.000000",
  "data": {
    "dispute_id": "DIS001",
    "outage_id": "OUT001",
    "sla_result_id": "SLA001",
    "reason": "MTTR measurement started before engineer notification",
    "status": "open"
  }
}
```

---

## Webhook Logging

Log every webhook delivery attempt on the receiver side, including:
- `webhook_id` and `event` type
- receipt timestamp
- signature verification result
- processing outcome

This log is essential for debugging delivery issues and satisfying audit requirements.

## Verifying Across Signature Versions

Pick the check from `X-Webhook-Signature-Version`; strip the `sha256=` prefix first.

```python
import hashlib, hmac

def verify(secret, raw_body, headers):
    version = headers["X-Webhook-Signature-Version"]
    signature = headers["X-Webhook-Signature"].removeprefix("sha256=")
    message = raw_body if version == "1" else f"{headers['X-Webhook-Timestamp']}.{raw_body}"
    expected = hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
```

For version 2 also reject timestamps more than 300 seconds old. Fixed vectors: `tests/test_webhook_signing_vectors.py`. Redirects are not followed, so register the final URL.

## Allowed Webhook URLs

- Scheme: `https` (`http` only when `ENVIRONMENT=local`).
- Port: 80 or 443.
- No fragment and no `user:password@` part.
- The host must not resolve to loopback, link-local, multicast, reserved or private addresses. `WEBHOOK_ALLOW_PRIVATE_NETWORKS=true` permits private ones.
- When `WEBHOOK_URL_ALLOWLIST` is set, the URL must start with one of its entries.
