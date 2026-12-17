"""Regression tests for app/core/config.py validation and safe dev defaults.

Every case uses an isolated ``Settings.model_construct`` instance so no
environment variable or .env file can influence the assertions.
"""

import pytest

from app.core.config import DEFAULT_SECRET_KEY, Settings, validate_critical_settings

VALID_FERNET_KEY = "V5OOA_Ao70n9OxGEbj1WmRsZX6vI4IdtuJ_jYcIhNDg="
SECURE_SECRET = "a-very-long-secure-secret-key-1234567890"


def make_settings(**overrides):
    defaults = {
        "PROJECT_NAME": "ApexChainx API",
        "VERSION": "1.0.0",
        "DEBUG": False,
        "DATABASE_URL": "postgresql://postgres:password@localhost:5432/apexchainx",
        "API_V1_PREFIX": "/api/v1",
        "ALLOWED_ORIGINS": ["http://localhost:3000"],
        "CELERY_BROKER_URL": "redis://localhost:6379/0",
        "CELERY_RESULT_BACKEND": "redis://localhost:6379/0",
        "CELERY_TASK_ALWAYS_EAGER": True,
        "STELLAR_NETWORK": "testnet",
        "CONTRACT_EXECUTION_MODE": "local_adapter",
        "ENVIRONMENT": "local",
        "SECRET_KEY": DEFAULT_SECRET_KEY,
        "PAYMENT_WEBHOOK_SECRET": "test-webhook-secret-1234",
        "WEBHOOK_SECRET_ENCRYPTION_KEY": VALID_FERNET_KEY,
    }
    defaults.update(overrides)
    return Settings.model_construct(**defaults)


def test_safe_local_defaults_validate():
    validate_critical_settings(make_settings())


def test_test_environment_keeps_the_dev_secret_default():
    validate_critical_settings(make_settings(ENVIRONMENT="test", SECRET_KEY=DEFAULT_SECRET_KEY))


def test_blank_required_text_fields_are_rejected_together():
    with pytest.raises(ValueError) as exc:
        validate_critical_settings(
            make_settings(PROJECT_NAME="  ", VERSION=" ", DATABASE_URL="   ")
        )

    message = str(exc.value)
    assert "PROJECT_NAME must not be empty" in message
    assert "VERSION must not be empty" in message
    assert "DATABASE_URL must not be empty" in message


def test_database_url_must_include_a_scheme():
    with pytest.raises(ValueError, match="DATABASE_URL must include a valid URL scheme"):
        validate_critical_settings(make_settings(DATABASE_URL="apexchainx-db"))


@pytest.mark.parametrize(
    "field",
    ["STELLAR_HORIZON_URL", "TX_INDEXER_HORIZON_URL"],
)
def test_horizon_urls_reject_non_http_schemes(field):
    with pytest.raises(ValueError, match=f"{field} must be an http\\(s\\) URL when set"):
        validate_critical_settings(make_settings(**{field: "ftp://horizon.example"}))


def test_api_version_bounds_and_format_are_enforced():
    with pytest.raises(ValueError, match="VERSION must fall within"):
        validate_critical_settings(make_settings(VERSION="2.0.0"))

    with pytest.raises(ValueError, match="API_VERSION_MIN_SUPPORTED must not be greater"):
        validate_critical_settings(make_settings(API_VERSION_MIN_SUPPORTED="2.0.0"))

    with pytest.raises(ValueError, match="VERSION must be a dotted numeric version"):
        validate_critical_settings(make_settings(VERSION="v1.two"))


@pytest.mark.parametrize(
    ("value", "expected_message"),
    [
        ("30,soon", "comma-separated list of integers"),
        (" , ", "must contain at least one value"),
        ("-1", "values must be >= 0"),
    ],
)
def test_webhook_retry_delays_are_validated(value, expected_message):
    with pytest.raises(ValueError, match=expected_message):
        validate_critical_settings(make_settings(WEBHOOK_RETRY_BASE_DELAYS=value))


def test_production_requires_both_webhook_secrets():
    with pytest.raises(ValueError) as exc:
        validate_critical_settings(
            make_settings(
                ENVIRONMENT="production",
                SECRET_KEY=SECURE_SECRET,
                PAYMENT_WEBHOOK_SECRET="",
                WEBHOOK_SECRET_ENCRYPTION_KEY="",
            )
        )

    message = str(exc.value)
    assert "PAYMENT_WEBHOOK_SECRET must not be empty" in message
    assert "WEBHOOK_SECRET_ENCRYPTION_KEY must not be empty" in message


def test_eager_celery_is_rejected_outside_dev_environments():
    with pytest.raises(ValueError, match="CELERY_TASK_ALWAYS_EAGER must be false outside development"):
        validate_critical_settings(
            make_settings(
                ENVIRONMENT="staging",
                SECRET_KEY=SECURE_SECRET,
                CELERY_TASK_ALWAYS_EAGER=True,
            )
        )
