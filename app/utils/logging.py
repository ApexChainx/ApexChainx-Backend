import json
import logging
from datetime import UTC, datetime
from typing import Any

from app.core.logging_config import JsonFormatter, configure_logging
from app.core.pii import redact_value
from app.utils.correlation_ctx import get_correlation_id


class StructuredLogger:
    """Structured logger that emits standardized JSON fields.

    Each record's message is a JSON object, so callers that read the raw log
    message still get a structured payload. Request fields (``request_id``,
    ``correlation_id``, ``user``, ``route``) are read from the request logging
    context at format time, so callers do not need to pass them for every log
    line. Explicit keyword arguments are emitted as top-level fields and
    override context values when present.
    """

    def __init__(self, name: str):
        self.logger = logging.getLogger(name)

    def _format_message(self, level: str, message: str, **kwargs: Any) -> str:
        """Format a log message with structured context."""
        log_entry: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": level,
            "message": message,
            "logger": self.logger.name,
        }

        # Add correlation ID if available
        correlation_id = get_correlation_id()
        if correlation_id:
            log_entry["correlation_id"] = correlation_id

        # Add any additional context
        for key, value in kwargs.items():
            if key not in log_entry:
                log_entry[key] = value

        return json.dumps(log_entry, default=str)

    def _emit(
        self,
        log_level: int,
        level_name: str,
        message: str,
        *,
        exc_info: bool = False,
        **kwargs: Any,
    ) -> None:
        kwargs = redact_value(kwargs)
        payload = self._format_message(level_name, message, **kwargs)
        self.logger.log(log_level, payload, extra={"structured_fields": kwargs}, exc_info=exc_info)

    def debug(self, message: str, **kwargs: Any) -> None:
        """Log a debug message."""
        self._emit(logging.DEBUG, "DEBUG", message, **kwargs)

    def info(self, message: str, **kwargs: Any) -> None:
        """Log an info message."""
        self._emit(logging.INFO, "INFO", message, **kwargs)

    def warning(self, message: str, **kwargs: Any) -> None:
        """Log a warning message."""
        self._emit(logging.WARNING, "WARNING", message, **kwargs)

    def error(self, message: str, **kwargs: Any) -> None:
        """Log an error message."""
        self._emit(logging.ERROR, "ERROR", message, **kwargs)

    def critical(self, message: str, **kwargs: Any) -> None:
        """Log a critical message."""
        self._emit(logging.CRITICAL, "CRITICAL", message, **kwargs)

    def exception(self, message: str, **kwargs: Any) -> None:
        """Log an exception with traceback."""
        kwargs.setdefault("exception", True)
        self._emit(logging.ERROR, "ERROR", message, exc_info=True, **kwargs)


def get_structured_logger(name: str) -> StructuredLogger:
    """Get a structured logger instance."""
    return StructuredLogger(name)


__all__ = ["StructuredLogger", "get_structured_logger", "JsonFormatter", "configure_logging"]

# Create default structured loggers for common modules
api_logger = get_structured_logger("api")
task_logger = get_structured_logger("task")
audit_logger = get_structured_logger("audit")
metrics_logger = get_structured_logger("metrics")
