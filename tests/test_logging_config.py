import io
import json
import logging

from app.core.logging_config import (
    JsonFormatter,
    SERVICE_NAME,
    clear_request_context,
    configure_logging,
    set_request_context,
)
from app.utils.logging import get_structured_logger


def _make_record(message: str = "test message", level: int = logging.INFO) -> logging.LogRecord:
    return logging.LogRecord("test.logger", level, __file__, 1, message, (), None)


def test_json_formatter_includes_standard_fields_with_context():
    clear_request_context()
    set_request_context(
        request_id="req-123",
        correlation_id="req-123",
        route="/api/v1/outages",
        user="engineer@example.com",
    )
    try:
        payload = json.loads(JsonFormatter().format(_make_record()))
    finally:
        clear_request_context()

    assert payload["service"] == SERVICE_NAME
    assert payload["level"] == "INFO"
    assert payload["message"] == "test message"
    assert payload["request_id"] == "req-123"
    assert payload["correlation_id"] == "req-123"
    assert payload["user"] == "engineer@example.com"
    assert payload["route"] == "/api/v1/outages"


def test_json_formatter_has_null_context_fields_when_absent():
    clear_request_context()
    payload = json.loads(JsonFormatter().format(_make_record()))

    for field in ("request_id", "correlation_id", "user", "route"):
        assert field in payload
        assert payload[field] is None


def test_structured_logger_extra_fields_override_context():
    clear_request_context()
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())

    logger_name = "test.structured.override"
    logger = logging.getLogger(logger_name)
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(logging.INFO)

    try:
        set_request_context(request_id="ctx-1", correlation_id="ctx-1", route="/ctx")
        structured = get_structured_logger(logger_name)
        structured.info("hello", route="/explicit", status_code=200, duration_ms=1.5)
    finally:
        clear_request_context()

    payload = json.loads(stream.getvalue())
    assert payload["request_id"] == "ctx-1"
    assert payload["correlation_id"] == "ctx-1"
    assert payload["route"] == "/explicit"
    assert payload["status_code"] == 200
    assert payload["duration_ms"] == 1.5


def test_configure_logging_is_idempotent():
    configure_logging("INFO")
    handlers_before = len(logging.getLogger().handlers)
    configure_logging("INFO")
    assert len(logging.getLogger().handlers) == handlers_before
