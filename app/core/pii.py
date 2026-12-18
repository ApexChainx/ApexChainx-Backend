"""PII and secret redaction for logs and exports.

Credentials (bearer tokens, ``password=...``, Stellar secret keys, URL
passwords) are handled by ``app.middleware.redaction.redact_text``. This module
adds PII masking (emails, phone numbers, JWTs, card numbers), key-based
redaction for structured data, a logging filter, and the helpers used by the
export code paths.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import Any

__all__ = [
    "REDACTED",
    "PIIRedactionFilter",
    "install_pii_filter",
    "mask_email",
    "mask_phone",
    "redact_pii_text",
    "redact_value",
]

REDACTED = "[REDACTED]"
MAX_DEPTH = 12

# Whole words in a key name meaning "never emit the value".
_SECRET_WORDS = frozenset(
    {
        "password", "passwd", "secret", "token", "authorization", "apikey",
        "cookie", "ssn", "cvv", "bvn", "nin", "mnemonic", "seed", "pin",
    }
)
_SECRET_FRAGMENTS = ("api_key", "private_key", "secret_key", "access_key", "card_number")
# "token_id", "password_changed_at" etc. describe a secret but are not one.
_SAFE_SUFFIXES = frozenset({"id", "ids", "count", "type", "ttl", "at", "expires", "expiry"})
# Exact (normalized) key names holding personal data.
_FULL_PII_KEYS = frozenset(
    {
        "full_name", "first_name", "last_name", "surname", "dob", "date_of_birth",
        "birth_date", "ip_address", "client_ip", "national_id", "passport_number",
        "tax_id", "street_address", "home_address",
    }
)
_EMAIL_WORDS = frozenset({"email", "emails"})
_PHONE_WORDS = frozenset({"phone", "mobile", "msisdn"})

_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_PHONE = re.compile(
    r"(?<![\w.])(?:\+\d{1,3}[\s.-]?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}|0[789]\d{9})(?!\w)"
)
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")

_configured_cache: frozenset[str] | None = None


def mask_email(value: str) -> str:
    local, sep, domain = value.partition("@")
    if not sep or not local or not domain:
        return REDACTED
    return f"{local[:1]}***@{domain}"


def mask_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value)
    if len(digits) < 4:
        return REDACTED
    return f"{'*' * (len(digits) - 4)}{digits[-4:]}"


def _luhn_ok(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _redact_secrets(text: str) -> str:
    # Imported lazily so this module has no import-time dependency on app packages.
    from app.middleware.redaction import redact_text

    return redact_text(text)


def redact_pii_text(text: str) -> str:
    """Scrub secrets and PII out of free text (log lines, error messages)."""
    if not text:
        return text
    text = _redact_secrets(text)
    text = _JWT.sub(REDACTED, text)
    text = _EMAIL.sub(lambda m: mask_email(m.group(0)), text)
    text = _CARD.sub(lambda m: REDACTED if _luhn_ok(m.group(0)) else m.group(0), text)
    text = _PHONE.sub(lambda m: mask_phone(m.group(0)), text)
    return text


def _configured_sensitive_keys() -> frozenset[str]:
    """Keys the app already treats as sensitive (settings.AUDIT_SENSITIVE_FIELDS)."""
    global _configured_cache
    if _configured_cache is None:
        try:
            from app.core.config import settings

            raw = getattr(settings, "AUDIT_SENSITIVE_FIELDS", ()) or ()
            if isinstance(raw, str):
                raw = raw.split(",")
            _configured_cache = frozenset(
                str(k).strip().lower() for k in raw if str(k).strip()
            )
        except Exception:
            return frozenset()
    return _configured_cache


def _classify_key(key: Any) -> str | None:
    normalized = _CAMEL.sub("_", str(key)).lower().replace("-", "_")
    words = [w for w in re.split(r"[^a-z0-9]+", normalized) if w]
    if not words:
        return None
    if normalized in _configured_sensitive_keys() or normalized in _FULL_PII_KEYS:
        return "full"
    if words[-1] in _SAFE_SUFFIXES:
        return None
    if any(w in _SECRET_WORDS for w in words) or any(f in normalized for f in _SECRET_FRAGMENTS):
        return "full"
    if any(w in _EMAIL_WORDS for w in words):
        return "email"
    if any(w in _PHONE_WORDS for w in words):
        return "phone"
    return None


def redact_value(value: Any, key: Any = None, _depth: int = 0) -> Any:
    """Return a redacted copy of ``value``; ``key`` (if given) drives key-based rules."""
    if key is not None:
        kind = _classify_key(key)
        if kind == "full":
            return value if value in (None, "") else REDACTED
        if kind == "email" and isinstance(value, str):
            return mask_email(value) if value else value
        if kind == "phone" and isinstance(value, str):
            return mask_phone(value) if value else value
    if isinstance(value, (Mapping, list, tuple, set, frozenset)) and _depth >= MAX_DEPTH:
        return REDACTED
    if isinstance(value, Mapping):
        return {k: redact_value(v, k, _depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        items = [redact_value(v, None, _depth + 1) for v in value]
        return items if isinstance(value, list) else tuple(items)
    if isinstance(value, (set, frozenset)):
        return {redact_value(v, None, _depth + 1) for v in value}
    if isinstance(value, str):
        return redact_pii_text(value)
    return value


class PIIRedactionFilter(logging.Filter):
    """Scrub the rendered message, args, traceback and structured fields."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        record.msg = redact_pii_text(message)
        record.args = ()

        exc = record.exc_info
        if exc and exc[0] is not None:
            record.exc_text = redact_pii_text(logging.Formatter().formatException(exc))
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = redact_pii_text(record.exc_text)
        if record.stack_info:
            record.stack_info = redact_pii_text(record.stack_info)

        structured = getattr(record, "structured_fields", None)
        if isinstance(structured, dict):
            record.structured_fields = redact_value(structured)
        return True


def install_pii_filter() -> None:
    """Attach the filter to every handler on the root and uvicorn loggers."""
    pii_filter = PIIRedactionFilter()
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(name).handlers:
            if not any(isinstance(f, PIIRedactionFilter) for f in handler.filters):
                handler.addFilter(pii_filter)
