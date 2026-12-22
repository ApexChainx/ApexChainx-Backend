# Configuration Drift Detection Checklist

Use this checklist before every dev/staging/prod release and after any
infrastructure change that touches environment variables, `.env` files,
container definitions, deploy manifests, or secret stores. The goal is to catch
configuration drift before it changes authentication, persistence, webhook, or
contract-execution behaviour.

## 1. Establish the source of truth

- [ ] Confirm `app/core/config.py` and `.env.example` are the only definitions of setting names and defaults.
- [ ] Confirm every deployment manifest references the same canonical setting names (case-insensitive matches are accepted by `BaseSettings`, but spelling must not drift).
- [ ] Confirm no environment contains an untracked ad-hoc setting; startup uses `extra="forbid"`, so unknown keys must be removed rather than renamed locally.
- [ ] Confirm `.env` files are not committed and that secret values come from the environment or the platform secret store.

## 2. Compare dev/staging/prod values

Export a sanitized inventory from each environment (names and non-secret values
only) and diff it against `.env.example`:

```bash
python -c "from app.core.config import Settings; s=Settings(); print(s.model_dump_json(indent=2))" > settings.json
git diff --no-index .env.example settings.local.json
```

Review every difference explicitly:

- [ ] `ENVIRONMENT` is `local` or `test` only where development defaults are acceptable; staging and production must pass the strict security guard.
- [ ] `PROJECT_NAME`, `VERSION`, `API_V1_PREFIX`, and supported API versions match the release being deployed.
- [ ] `ALLOWED_ORIGINS` has no `*`, uses explicit `http://`/`https://` origins, and matches the front-end domains for that environment.
- [ ] `DATABASE_URL`, `DATABASE_AUDIT_URL`, `CELERY_BROKER_URL`, and `CELERY_RESULT_BACKEND` point to the intended environment; cross-environment database access is treated as drift.
- [ ] `CELERY_TASK_ALWAYS_EAGER=false` outside local/test; eager mode disables retry, backoff, circuit-breaker, and dead-letter handling.
- [ ] `STELLAR_NETWORK` and `CONTRACT_EXECUTION_MODE` match the deployment's intended network and execution path; `futurenet`/`standalone` must never leak into staging or prod by accident.
- [ ] `STELLAR_HORIZON_URL` and `TX_INDEXER_HORIZON_URL` either use the intended endpoint or remain empty to derive it.
- [ ] Webhook retry, concurrency, max-retry, and indexer/block-poller bounds match the tuned values for the environment and pass the startup validation ranges.
- [ ] Security-sensitive settings (`SECRET_KEY`, `IMPERSONATION_SIGNING_KEY`, `PAYMENT_WEBHOOK_SECRET`, `WEBHOOK_SECRET_ENCRYPTION_KEY`, `TRUSTED_PROXY_COUNT`, `PAYMENT_ASSET_CODE`, `PAYMENT_FROM_ADDRESS`, `PAYMENT_TO_ADDRESS`) exist everywhere required and satisfy the rules in `docs/CONFIG_REFERENCE.md`.

Do not print secret values into tickets, logs, or chat. Compare secret presence,
length class, and fingerprint with a secret manager; never paste the value.

## 3. Verify startup validation in each environment

- [ ] Run `python -c "from app.main import app; print(app.title)"` with the environment's real configuration (or a sanitized equivalent) and confirm it exits 0.
- [ ] If validation fails, confirm the full `Invalid startup configuration:` list is captured and every item is fixed before retrying.
- [ ] Confirm the process is restarted after every configuration change; `Settings` is created at import time and is not re-read lazily.
- [ ] Confirm a rejected bad value fails closed (startup error) rather than falling back to a development default in staging/prod.

## 4. Verify runtime behaviour after deployment

- [ ] Hit the health endpoint and one authenticated read endpoint; confirm the expected environment/version is reported.
- [ ] Confirm webhook dispatch uses the expected secrets and retry bounds, and that test/demo webhook URLs are not present in staging/prod.
- [ ] Confirm CORS rejects an unexpected origin and accepts one explicit allowed origin.
- [ ] Confirm payments/contract actions use the intended Stellar network and Horizon URL before any real transaction is allowed.
- [ ] Confirm audit logging is enabled and that sensitive-field redaction still matches `AUDIT_SENSITIVE_FIELDS`.

## 5. Record and own the result

- [ ] Save the sanitized diff, startup output, and verification results with the release record.
- [ ] Name an owner for every intentional environment-specific difference and include an expiry/review date.
- [ ] File a follow-up for any drift that cannot be fixed in the current release.

## Security and operational impact

Configuration drift can silently weaken authentication (`SECRET_KEY`,
`TRUSTED_PROXY_COUNT`), expose data to the wrong origins (`ALLOWED_ORIGINS`),
send secrets or transactions to the wrong network (`STELLAR_*`, `PAYMENT_*`),
and change retry/concurrency behaviour in ways that cause duplicate webhook
deliveries or dropped work (`CELERY_*`, `WEBHOOK_*`, indexer bounds). Treat an
unexplained difference between environments as a release blocker until its
owner and impact are documented.

## Verification steps

1. Run `pytest tests/test_config_validation_hardening.py tests/test_env_example_completeness.py` locally.
2. Complete sections 1–4 for dev, staging, and prod.
3. Attach the sanitized checklist and any accepted differences to the release ticket.
