import io
import json
import logging

from app.core.logging_config import (
    JsonFormatter,
    clear_request_context,
    configure_logging,
    set_request_context,
)
from app.core.pii import (
    REDACTED,
    PIIRedactionFilter,
    install_pii_filter,
    mask_email,
    mask_phone,
    redact_pii_text,
    redact_value,
)
from app.utils.logging import get_structured_logger


def test_mask_email_and_phone():
    assert mask_email("john@example.com") == "j***@example.com"
    assert mask_email("not-an-email") == REDACTED
    assert mask_phone("+234 814 554 9926") == "*********9926"


def test_redact_pii_text_masks_pii_and_secrets():
    out = redact_pii_text("login jane@example.com password=hunter2 phone 08145549926")
    assert "jane@example.com" not in out
    assert "j***@example.com" in out
    assert "hunter2" not in out
    assert "08145549926" not in out
    assert "9926" in out


def test_redact_pii_text_is_idempotent():
    once = redact_pii_text("jane@example.com 08145549926")
    assert redact_pii_text(once) == once


def test_redact_jwt_stellar_secret_and_card():
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc123_-sig"
    secret = "S" + "A" * 55
    out = redact_pii_text(f"cookie {jwt} key {secret} card 4111111111111111")
    assert jwt not in out
    assert secret not in out
    assert "4111111111111111" not in out
    # Digit runs that fail the Luhn check are left alone.
    assert "1234567890123456" in redact_pii_text("ref 1234567890123456")


def test_redact_value_by_key_nested():
    data = {
        "user": {"email": "a@b.com", "password": "x", "note": "hi", "phone": "08145549926"},
        "items": [{"api_key": "key-value-123"}],
        "token_id": "tok_123",
        "site_name": "Lagos",
        "password": None,
    }
    out = redact_value(data)
    assert out["user"]["email"] == "a***@b.com"
    assert out["user"]["password"] == REDACTED
    assert out["user"]["note"] == "hi"
    assert out["user"]["phone"].endswith("9926") and out["user"]["phone"] != "08145549926"
    assert out["items"][0]["api_key"] == REDACTED
    assert out["token_id"] == "tok_123"
    assert out["site_name"] == "Lagos"
    assert out["password"] is None


def test_wallet_addresses_are_not_redacted():
    address = "G" + "A" * 55
    assert redact_value({"address": address})["address"] == address


def test_redact_value_does_not_mutate_input():
    data = {"email": "a@b.com"}
    redact_value(data)
    assert data["email"] == "a@b.com"


def test_filter_scrubs_message_args_and_traceback(caplog):
    logger = logging.getLogger("pii-test")
    pii_filter = PIIRedactionFilter()
    logger.addFilter(pii_filter)
    try:
        with caplog.at_level(logging.INFO, logger="pii-test"):
            logger.info("user %s password=%s", "jane@example.com", "hunter2")
            try:
                raise ValueError("bad token=abc123")
            except ValueError:
                logger.exception("failed")
    finally:
        logger.removeFilter(pii_filter)
    assert "hunter2" not in caplog.text
    assert "jane@example.com" not in caplog.text
    assert "abc123" not in caplog.text


def test_json_log_output_masks_context_and_structured_fields():
    clear_request_context()
    set_request_context(request_id="r1", route="/x", user="engineer@example.com")
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(PIIRedactionFilter())
    logger = logging.getLogger("test.pii.json")
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(logging.INFO)
    try:
        get_structured_logger("test.pii.json").info(
            "signup jane@example.com",
            email="jane@example.com",
            password="hunter2",
            full_name="Jane Doe",
        )
    finally:
        clear_request_context()

    raw = stream.getvalue()
    for leaked in ("engineer@example.com", "jane@example.com", "hunter2", "Jane Doe"):
        assert leaked not in raw
    assert json.loads(raw)["user"] == "e***@example.com"


def test_configure_logging_installs_pii_filter():
    configure_logging("INFO")
    handlers = logging.getLogger().handlers
    assert any(isinstance(f, PIIRedactionFilter) for h in handlers for f in h.filters)


def test_install_pii_filter_is_idempotent():
    handler = logging.StreamHandler(io.StringIO())
    uvicorn_access = logging.getLogger("uvicorn.access")
    uvicorn_access.addHandler(handler)
    try:
        install_pii_filter()
        install_pii_filter()
        assert sum(isinstance(f, PIIRedactionFilter) for f in handler.filters) == 1
    finally:
        uvicorn_access.removeHandler(handler)
