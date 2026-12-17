import uuid
from typing import Optional

from app.core.logging_config import (
    correlation_id_var,
    get_correlation_id as _get_correlation_id,
    get_request_id,
    set_correlation_id as _set_correlation_id,
)

__all__ = [
    "correlation_id_var",
    "get_correlation_id",
    "get_request_id",
    "set_correlation_id",
    "generate_correlation_id",
    "get_or_generate_correlation_id",
]


def get_correlation_id() -> Optional[str]:
    """Get the current correlation ID from context."""
    return _get_correlation_id()


def set_correlation_id(correlation_id: str) -> None:
    """Set the correlation ID in the current context."""
    _set_correlation_id(correlation_id)


def generate_correlation_id() -> str:
    """Generate a new correlation ID."""
    return str(uuid.uuid4())


def get_or_generate_correlation_id() -> str:
    """Get existing correlation ID or generate a new one."""
    correlation_id = get_correlation_id()
    if correlation_id is None:
        correlation_id = generate_correlation_id()
        set_correlation_id(correlation_id)
    return correlation_id
