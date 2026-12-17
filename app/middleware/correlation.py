import hashlib
import time

from fastapi import Request

from app.core.exceptions import ApexException
from app.core.logging_config import (
    clear_request_context,
    get_log_user,
    set_request_context,
)
from app.middleware.redaction import redact_text
from app.utils.correlation_ctx import generate_correlation_id, get_or_generate_correlation_id, set_correlation_id
from app.utils.logging import get_structured_logger

logger = get_structured_logger("access")


def _hash_value(value: str | None) -> str | None:
    if value is None:
        return None
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def _user_label(request: Request) -> str | None:
    """Return the standardized ``user`` field for the current request."""
    label = getattr(request.state, "log_user", None)
    if label:
        return str(label)
    label = get_log_user()
    if label:
        return label
    user = getattr(request.state, "user", None)
    if user is None:
        return None
    if isinstance(user, str):
        return user
    return getattr(user, "email", None) or getattr(user, "id", None)


# Add per-user API rate limits using Redis sliding-window counter
class CorrelationMiddleware:
    """ASGI-native middleware to add correlation IDs to requests and enable request tracing.

    Emits structured access logs with:
    - request_id and correlation_id (the same request trace ID)
    - user (authenticated user email/id, or service actor)
    - route (URL path or route template)
    - method (HTTP method)
    - status (HTTP response status)
    - duration_ms (request duration)
    - query_hash (SHA-256 prefix of query string)
    - user_id_hash (SHA-256 prefix of user identifier, if authenticated)
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive)

        correlation_id = (
            request.headers.get("X-Correlation-ID")
            or request.headers.get("X-Request-ID")
            or get_or_generate_correlation_id()
            or generate_correlation_id()
        )
        set_correlation_id(correlation_id)
        set_request_context(
            request_id=correlation_id,
            correlation_id=correlation_id,
            route=request.url.path,
            user=None,
        )
        request.state.correlation_id = correlation_id
        request.state.request_id = correlation_id

        start_time = time.time()
        query_hash = _hash_value(str(request.query_params)) if request.query_params else None
        route_template: str | None = None
        user_id_hash: str | None = None

        async def send_wrapper(message):
            nonlocal route_template, user_id_hash
            if message["type"] == "http.response.start":
                headers = dict(message.get("headers", []))
                headers[b"x-correlation-id"] = correlation_id.encode()
                message["headers"] = list(headers.items())

                status_code = message.get("status", 0)

                if request.scope.get("route"):
                    route = request.scope.get("route")
                    if route is not None:
                        route_template = getattr(route, "path", None)

                try:
                    if hasattr(request.state, "user") and request.state.user:
                        uid = str(getattr(request.state.user, "id", ""))
                        if uid:
                            user_id_hash = _hash_value(uid)
                except (AttributeError, TypeError, ValueError):
                    pass  # user object may not have expected shape; non-critical for logging

                duration_ms = (time.time() - start_time) * 1000
                user = _user_label(request)
                route = route_template or request.url.path

                logger.info(
                    "Request completed",
                    request_id=correlation_id,
                    correlation_id=correlation_id,
                    user=user,
                    route=route,
                    trace_id=correlation_id,
                    method=request.method,
                    route_template=route_template,
                    status=status_code,
                    duration_ms=round(duration_ms, 2),
                    query_hash=query_hash,
                    user_id_hash=user_id_hash,
                )

            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except ApexException:
            raise  # already typed; let FastAPI exception handlers process it
        except Exception as exc:
            duration_ms = (time.time() - start_time) * 1000
            logger.error(
                "Request failed",
                request_id=correlation_id,
                correlation_id=correlation_id,
                user=_user_label(request),
                route=route_template or request.url.path,
                trace_id=correlation_id,
                method=request.method,
                route_template=route_template,
                error=redact_text(str(exc)),
                duration_ms=round(duration_ms, 2),
                query_hash=query_hash,
                user_id_hash=user_id_hash,
            )
            raise
        finally:
            clear_request_context()
