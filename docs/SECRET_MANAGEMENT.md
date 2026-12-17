# Webhook and API key secrets

| Secret | Storage | Rotation |
|---|---|---|
| API keys | SHA-256 hash only (`hash_token`) | Create a new key, switch the client, revoke the old one (`DELETE /api/v1/api-keys/{key_id}`) |
| Webhook signing secrets | Encrypted with `WEBHOOK_SECRET_ENCRYPTION_KEY` (Fernet) | Rotate through the webhook rotate-secret route; the old secret stays valid for `WEBHOOK_SECRET_GRACE_HOURS` (24) |
| `PAYMENT_WEBHOOK_SECRET` | Environment | Replace and redeploy; coordinate with the provider |

## Avoiding exposure

- Never log secrets or put them in URLs.
- Keep `.env` out of git; `.env.example` holds placeholders only.
- Audit details are scrubbed by `app/services/scrubber.py`.

To verify: `SELECT * FROM api_keys LIMIT 1;` shows a hash, not an `ak_` value.
