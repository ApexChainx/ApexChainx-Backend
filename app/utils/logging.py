import logging
from typing import Any

from app.core.logging_config import JsonFormatter, configure_logging


class StructuredLogger:
    """Structured logger that emits standardized JSON fields.

    Request fields (``request_id``, ``correlation_id``, ``user``, ``route``)
    are read from the request logging context at format time, so callers do
    not need to pass them for every log line. Explicit keyword arguments are
    emitted as extra fields and override context values when present.
    """

    def __init__(self, name: str):
        self.logger = logging.getLogger(name)

    def _emit(self, level: int, message: str, *, exc_info: bool = False, **kwargs: Any) -> None:
        self.logger.log(level, message, extra={"structured_fields": kwargs}, exc_info=exc_info)

    def debug(self, message: str, **kwargs: Any) -> None:
        """Log a debug message."""
        self._emit(logging.DEBUG, message, **kwargs)

    def info(self, message: str, **kwargs: Any) -> None:
        """Log an info message."""
        self._emit(logging.INFO, message, **kwargs)

    def warning(self, message: str, **kwargs: Any) -> None:
        """Log a warning message."""
        self._emit(logging.WARNING, message, **kwargs)

    def error(self, message: str, **kwargs: Any) -> None:
        """Log an error message."""
        self._emit(logging.ERROR, message, **kwargs)

    def critical(self, message: str, **kwargs: Any) -> None:
        """Log a critical message."""
        self._emit(logging.CRITICAL, message, **kwargs)

    def exception(self, message: str, **kwargs: Any) -> None:
        """Log an exception with traceback."""
        self._emit(logging.ERROR, message, exc_info=True, **kwargs)


def get_structured_logger(name: str) -> StructuredLogger:
    """Get a structured logger instance."""
    return StructuredLogger(name)


__all__ = ["StructuredLogger", "get_structured_logger", "JsonFormatter", "configure_logging"]

# Create default structured loggers for common modules
api_logger = get_structured_logger("api")
task_logger = get_structured_logger("task")
audit_logger = get_structured_logger("audit")
metrics_logger = get_structured_logger("metrics")
