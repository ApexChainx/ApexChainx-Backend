# Payment settlement flow

Code: `app/repositories/payment_repository.py`, `app/api/v1/endpoints/payments.py`, `app/models/payment.py`.

## Creation

Resolving an outage stores an SLA result and calls `create_for_sla_result`, which creates one `pending`
payment per result (reward or penalty, always a positive amount). Calling it again returns the existing row.

No Stellar transaction is submitted yet: `transaction_hash` is `simulated-<random>`.

## States

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> confirmed
    pending --> failed
    failed --> pending : retry
    confirmed --> [*]
```

Any other change is refused with 422. `confirmed` is final.

## Who changes the status

| Source | Endpoint or task | Notes |
|--------|------------------|-------|
| Provider | `POST /api/v1/payments/provider-callback` | HMAC signed, nonce required; see `provider_callback` in `payments.py` |
| Admin | `POST /api/v1/payments/{id}/reconcile` | Body `{"status": "confirmed"}` or `"failed"` |
| Block poller | `poll_stellar_blocks` | Confirms pending rows whose hash closed on Horizon; off by default |

```bash
curl -s -X POST http://localhost:8000/api/v1/payments/$PAYMENT_ID/reconcile \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"status":"failed"}'
```

## Failure recovery

1. List failed payments: `GET /api/v1/payments/retry-queue` (engineer).
2. Retry: `POST /api/v1/payments/{id}/retry` (engineer), or `POST /api/v1/payments/retry-queue/{id}/retry` (admin).
   A payment can be retried 3 times; after that the call returns 409.
3. Check the history: `GET /api/v1/payments/{id}/history` or `/reconciliation-history` (engineer).

A retry only sets the status back to `pending` and counts the attempt; it does not resubmit anything.
When a provider callback reports `failed` and retries remain, this happens immediately, so the payment shows as
`pending`. `next_retry_at` and the 30 second to 1 hour backoff are informational: no scheduler acts on them.

A callback that repeats the current status returns 200 and changes nothing. A refused transition is recorded in
the audit log as `callback_rejected_invalid_transition` and `payment_dead_letter`.
