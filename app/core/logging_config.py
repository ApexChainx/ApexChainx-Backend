"""Standardized structured logging configuration for ApexChainx Backend.

Every log record emitted by a configured logger is a single JSON object with a
stable set of fields:

- ``timestamp`` (UTC ISO-8601)
- ``level``
- ``message``
- ``logger``
- ``service`` (always ``apexchainx-be``)
- ``request_id`` and ``correlation_id`` (kept identical for compatibility)
- ``user`` (user email/id, or ``service:<key_id>`` for API keys)
- ``route`` (request path)

Request context is stored in ``contextvars`` so async handlers, services, and
Celery tasks see the same values without passing arguments around.

The handler is configured with ``LOG_FORMAT=json`` for JSON lines. The default
``plaintext`` format still stamps ``correlation_id`` on every record through
``CorrelationIdFilter``.
"""
from __future__ import annotations

import json
import logging
import logging.config
import os
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, Optional

from app.core.pii import install_pii_filter, redact_value

SERVICE_NAME = "apexchainx-be"
CONTEXT_FIELDS = ("request_id", "correlation_id", "user", "route")

request_id_var: ContextVar[Optional[str]] = ContextVar("log_request_id", default=None)
correlation_id_var: ContextVar[Optional[str]] = ContextVar("log_correlation_id", default=None)
user_var: ContextVar[Optional[str]] = ContextVar("log_user", default=None)
route_var: ContextVar[Optional[str]] = ContextVar("log_route", default=None)


def set_request_id(request_id: Optional[str]) -> None:
    request_id_var.set(request_id)
    correlation_id_var.set(request_id)


def get_request_id() -> Optional[str]:
    return request_id_var.get()


def set_correlation_id(correlation_id: Optional[str]) -> None:
    correlation_id_var.set(correlation_id)
    request_id_var.set(correlation_id)


def get_correlation_id() -> Optional[str]:
    return correlation_id_var.get()


def set_log_user(user: Optional[str]) -> None:
    user_var.set(user)


def get_log_user() -> Optional[str]:
    return user_var.get()


def set_log_route(route: Optional[str]) -> None:
    route_var.set(route)


def get_log_route() -> Optional[str]:
    return route_var.get()


def set_request_context(
    *,
    request_id: Optional[str] = None,
    correlation_id: Optional[str] = None,
    route: Optional[str] = None,
    user: Optional[str] = None,
) -> None:
    """Set the full request-scoped logging context.

    ``request_id`` and ``correlation_id`` are mirrors of each other: when only
    one is supplied the other receives the same value.
    """
    if correlation_id is None and request_id is not None:
        correlation_id = request_id
    if request_id is None and correlation_id is not None:
        request_id = correlation_id
    request_id_var.set(request_id)
    correlation_id_var.set(correlation_id)
    route_var.set(route)
    user_var.set(user)


def clear_request_context() -> None:
    request_id_var.set(None)
    correlation_id_var.set(None)
    user_var.set(None)
    route_var.set(None)


def get_log_context() -> dict[str, Optional[str]]:
    correlation = get_correlation_id()
    request_id = get_request_id()
    if request_id is None:
        request_id = correlation
    return {
        "request_id": request_id,
        "correlation_id": correlation,
        "user": get_log_user(),
        "route": get_log_route(),
    }


class CorrelationIdFilter(logging.Filter):
    """Stamp the current request context onto every log record.

    Attaches ``correlation_id`` (plus ``request_id``, ``user`` and ``route``)
    so plain-text format strings and standard-library loggers can resolve the
    fields without extra wiring. Missing values become ``""`` so format
    strings never raise ``KeyError``.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        correlation_id = get_correlation_id() or ""
        context = get_log_context()
        record.correlation_id = correlation_id
        record.request_id = context["request_id"] or correlation_id
        record.user = context["user"] or ""
        record.route = context["route"] or ""
        return True


_STANDARD_RECORD_ATTRS = set(
    logging.LogRecord("", logging.INFO, "", 0, "", (), None).__dict__.keys()
) | {"message", "asctime", "structured_fields"}


class JsonFormatter(logging.Formatter):
    """Render every log record as one JSON object with standard fields."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
            "logger": record.name,
            "service": SERVICE_NAME,
        }
        context = get_log_context()
        for field in CONTEXT_FIELDS:
            if context.get(field) is None:
                stamped = getattr(record, field, None)
                if stamped not in (None, ""):
                    context[field] = stamped
        entry.update(context)

        # Per-record fields supplied via ``extra={"structured_fields": {...}}``
        structured = getattr(record, "structured_fields", None)
        if isinstance(structured, dict):
            for key, value in structured.items():
                if value is not None:
                    entry[key] = value

        # Per-record fields supplied via normal ``extra={...}``
        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_ATTRS or key.startswith("_"):
                continue
            if value is None and key in entry:
                continue
            entry[key] = value

        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        elif record.exc_text:
            entry["exception"] = record.exc_text

        return json.dumps(redact_value(entry), default=str)


class _JsonFormatter(JsonFormatter):
    """Backward-compatible name used by the dictConfig JSON formatter."""


def configure_logging(level: str | int | None = None) -> None:
    """Configure root logging from ``LOG_LEVEL`` and ``LOG_FORMAT``.

    Set ``LOG_FORMAT=json`` for JSON lines with the standard fields; the
    default is human-readable plaintext with the correlation ID. Calling this
    function again replaces the console handler instead of adding a second one.
    """
    if level is None:
        level = os.getenv("LOG_LEVEL", "INFO")
    if isinstance(level, str):
        level = level.upper()
    log_format = os.getenv("LOG_FORMAT", "plaintext").lower()

    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "filters": {
                "pii": {"()": "app.core.pii.PIIRedactionFilter"},
                "correlation_id": {
                    "()": "app.core.logging_config.CorrelationIdFilter",
                }
            },
            "formatters": {
                "plain": {
                    "format": "%(asctime)s [%(levelname)s] %(name)s %(correlation_id)s: %(message)s",
                },
                "json": {
                    "()": "app.core.logging_config._JsonFormatter",
                },
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "formatter": "json" if log_format == "json" else "plain",
                    "stream": "ext://sys.stdout",
                    "filters": ["correlation_id", "pii"],
                }
            },
            "root": {"level": level, "handlers": ["console"]},
        }
    )
    install_pii_filter()  # also covers uvicorn's own handlers (e.g. access logs)
