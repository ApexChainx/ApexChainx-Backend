import time
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.logging_config import clear_request_context, set_request_context
from app.utils.correlation import generate_correlation_id
from app.utils.logging import get_structured_logger

logger = get_structured_logger("correlation_middleware")


class CorrelationMiddleware(BaseHTTPMiddleware):
    """Middleware to add correlation/request IDs to requests and enable tracing."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Reuse the incoming correlation ID (or X-Request-ID) or generate one.
        correlation_id = (
            request.headers.get("X-Correlation-ID")
            or request.headers.get("X-Request-ID")
            or generate_correlation_id()
        )
        request_id = correlation_id

        # Add IDs to request state for easy access downstream.
        request.state.correlation_id = correlation_id
        request.state.request_id = request_id

        route = request.url.path
        set_request_context(
            request_id=request_id,
            correlation_id=correlation_id,
            route=route,
            user=None,
        )

        start_time = time.time()

        logger.info(
            "Incoming request",
            request_id=request_id,
            correlation_id=correlation_id,
            route=route,
            method=request.method,
            client_host=request.client.host if request.client else None,
            user_agent=request.headers.get("User-Agent"),
            user=None,
        )

        try:
            response = await call_next(request)
            duration_ms = (time.time() - start_time) * 1000

            response.headers["X-Correlation-ID"] = correlation_id

            user = getattr(request.state, "user", None)
            logger.info(
                "Request completed",
                request_id=request_id,
                correlation_id=correlation_id,
                route=route,
                method=request.method,
                status_code=response.status_code,
                duration_ms=round(duration_ms, 2),
                user=user,
            )

            return response

        except Exception as exc:
            duration_ms = (time.time() - start_time) * 1000
            user = getattr(request.state, "user", None)

            logger.error(
                "Request failed",
                request_id=request_id,
                correlation_id=correlation_id,
                route=route,
                method=request.method,
                error=str(exc),
                duration_ms=round(duration_ms, 2),
                user=user,
            )
            raise
        finally:
            clear_request_context()
