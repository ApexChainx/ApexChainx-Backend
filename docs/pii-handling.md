# PII Handling in Logs and Exports

Implementation: `app/core/pii.py`. Credentials are still handled by
`app/middleware/redaction.py`; `pii.py` builds on it and adds PII masking.

## Where redaction is applied
| Surface | Hook |
|---------|------|
| Plain and JSON logs | `PIIRedactionFilter` on the console handler (message, args, tracebacks) |
| JSON logs | `JsonFormatter.format` redacts the whole entry (context `user`, structured fields, extras) |
| `StructuredLogger` | kwargs are redacted before the payload is built |
| uvicorn handlers | `install_pii_filter()` (called from `configure_logging`) |
| SLA operations exports | `prepare_export_dataset(..., redact_pii=True)` |
| Outage CSV/JSON exports | `exporter._serialize_outage` |

## Rules
| Data | Treatment |
|------|-----------|
| passwords, tokens, API keys, Authorization, cookies, JWTs, Stellar secret keys, Luhn-valid card numbers, keys in `AUDIT_SENSITIVE_FIELDS` | fully redacted |
| email | masked (`j***@example.com`) |
| phone | masked, last 4 digits visible |
| full/first/last name, DOB, IP address, national ID | redacted when under a matching key |
| wallet addresses (public on-chain data) | not redacted |

## Out of scope / decisions
- GDPR data-subject exports (`app/services/gdpr.py`) intentionally return the requesting user's own data and are not masked.
- Redaction is pattern and key based and best-effort: add new sensitive field names to `app/core/pii.py`.
- `redact_pii=False` exists for internal callers that need raw values; no endpoint uses it.

## Security / operational impact
- Raw PII and credentials no longer reach log sinks, so log retention and access risk drops.
- Support workflows that searched logs by email should search by user ID or request ID.
- Exports show masked emails/phones; join back to the source system by ID when a full value is needed.
- Cost is a handful of regexes per log line and export row. Output is idempotent (masking twice is safe).
- Expected false positives: 13-19 digit numbers that pass the Luhn check, and 11-digit numbers starting 07/08/09, are masked.

## Verification
1. `python -m pytest tests/test_pii.py tests/test_pii_exports.py tests/test_log_redaction.py tests/test_logging_config.py -v`
2. `python -m pytest app/sla_operations -q`
3. Manual: run the snippet in the PR description and confirm no raw email, phone or password appears in output.
