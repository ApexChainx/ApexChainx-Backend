# Idempotency Contract

The backend caches responses for state-changing requests so a client can safely
retry after a timeout or connection reset. The implementation is
[`app/middleware/idempotency.py`](../app/middleware/idempotency.py); related
settings live in [`app/core/config.py`](../app/core/config.py).

## Scope

Only `POST`, `PUT`, `PATCH` and `DELETE` requests that carry an
`Idempotency-Key` header participate. Requests without the header, and all
safe methods (`GET`, `HEAD`, `OPTIONS`), pass through untouched.

## Cache key composition

The Redis key is:

```text
idempotency:{actor_hash}:{client_key}
```

- `client_key` is the exact `Idempotency-Key` header value.
- `actor_hash` is the first 16 hex characters of the SHA-256 of the bearer
  token, with an optional `Bearer ` prefix stripped. Unauthenticated requests
  use an empty actor segment, so keys are namespaced but not user-scoped.

This user scoping means two callers may independently use the same key value
without colliding.

## Payload fingerprint

Before touching Redis, the middleware computes:

```text
sha256(method : path : canonical_json(body))
```

An empty body is treated as `{}`. `canonical_json()` normalises object key
order, so resending the same JSON with reordered fields still matches.
A non-empty body that is not valid JSON is rejected with `400` before any
cache read or write; the key remains unused and a corrected retry succeeds.

## Response semantics

| Situation | Result |
| --- | --- |
| First successful (`2xx`) request | Response is cached and returned normally |
| Retry with same key and same fingerprint | Exact cached status, body and media type are replayed, with `Content-Location` set to the request path |
| Same key with a different fingerprint | `409` with detail `Idempotency-Key already used with different payload` |
| First request returns `4xx` or `5xx` | Nothing is cached; the same key may be retried |
| Redis unavailable | Circuit opens for 30 seconds and requests fail open (pass through uncached) |

Only `2xx` responses are cached. A transient server error therefore never
poisons a key: retry with the same key after the problem is resolved.

## TTL and bounded growth

Cached responses use `SETEX` with a TTL of
`IDEMPOTENCY_KEY_TTL_HOURS * 3600` seconds (default `24` → `86400`).

To bound growth *within* one TTL window, completed keys are also recorded in a
sorted set `idempotency:completed-index` scored by write time. Once the index
exceeds `IDEMPOTENCY_MAX_COMPLETED_KEYS` (default `50_000`), the oldest entries
and their cached responses are evicted immediately. All index bookkeeping is
best-effort: a Redis error there trips the same circuit breaker but never
fails the request.

## Client guidance

Generate one fresh key per logical operation (a UUID is a good default) and
reuse that key for every retry of that operation:

```bash
KEY=$(python -c "import uuid; print(uuid.uuid4())")

curl -X POST http://localhost:8000/api/v1/outages \
  -H "Authorization: Bearer $TOKEN" \
  -H "Idempotency-Key: $KEY" \
  -H 'Content-Type: application/json' \
  -d '{"site":"dc-1","reason":"power"}'
```

- Do **not** reuse a key for a different payload or endpoint; that is a `409`.
- Do **not** share one key across unrelated operations just to retry later.
- After a `5xx` or network failure, retry with the same key — it is safe.
- Treat `409` as a client bug: mint a new key for the new intent.
- The key is scoped to the authenticated user; an admin and an engineer can
  both use `key-1` without seeing each other's cached response.

IDEMPOTENCY_KEY_TTL_HOURS and IDEMPOTENCY_MAX_COMPLETED_KEYS are defined in
[`app/core/config.py`](../app/core/config.py); see
[`docs/CONFIG_REFERENCE.md`](CONFIG_REFERENCE.md) for the loading and
validation model.
