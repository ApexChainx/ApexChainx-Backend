"""ETag / If-None-Match middleware for GET and HEAD responses.

Generates a weak ETag from a bounded response-body prefix and honours
``If-None-Match`` on cacheable GET/HEAD requests. Non-2xx responses and
responses explicitly marked non-cacheable are forwarded untouched.
"""

import hashlib

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.utils.logging import get_structured_logger

logger = get_structured_logger("etag_middleware")
MAX_ETAG_BODY_BYTES = 1024 * 1024


def _compute_etag(body: bytes, content_length: str | None) -> str:
    digest = hashlib.sha256()
    digest.update(body)
    if content_length is not None:
        digest.update(b"|")
        digest.update(content_length.encode("ascii"))
    return f'W/"{digest.hexdigest()}"'


def _if_none_match_matches(if_none_match: str | None, etag: str) -> bool:
    if not if_none_match:
        return False
    if if_none_match.strip() == "*":
        return True

    opaque = etag[2:] if etag.startswith("W/") else etag
    for raw in if_none_match.split(","):
        candidate = raw.strip()
        if not candidate:
            continue
        if candidate == etag or candidate == opaque:
            return True
        if candidate.startswith("W/") and candidate[2:] == opaque:
            return True
    return False


def _header_value(headers: list[tuple[bytes, bytes]], name: bytes) -> str | None:
    return next((value.decode("latin-1") for key, value in headers if key.lower() == name), None)


def _is_cacheable(headers: list[tuple[bytes, bytes]]) -> bool:
    cache_control = (_header_value(headers, b"cache-control") or "").lower()
    return not any(
        directive in cache_control for directive in ("no-store", "no-cache", "private")
    )


class ETagMiddleware:
    """Add weak ETags and honour If-None-Match on safe GET/HEAD requests."""

    def __init__(
        self,
        app: ASGIApp,
        exclude_path_prefixes: set[str] | None = None,
        max_body_bytes: int = MAX_ETAG_BODY_BYTES,
    ) -> None:
        self.app = app
        self.exclude_path_prefixes = set(exclude_path_prefixes or ())
        self.max_body_bytes = max_body_bytes

    def _is_excluded(self, path: str) -> bool:
        return any(path.startswith(prefix) for prefix in self.exclude_path_prefixes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in ("GET", "HEAD"):
            await self.app(scope, receive, send)
            return

        if self._is_excluded(scope.get("path", "")):
            await self.app(scope, receive, send)
            return

        request_headers = dict(scope.get("headers", []))
        if_none_match = (
            request_headers[b"if-none-match"].decode("latin-1")
            if b"if-none-match" in request_headers
            else None
        )

        response_status: int | None = None
        response_headers: list[tuple[bytes, bytes]] = []
        body_prefix = bytearray()
        etag: str | None = None
        not_modified = False
        start_forwarded = False
        buffer_response = False

        async def send_with_etag(message: Message) -> None:
            nonlocal response_status, response_headers, buffer_response
            nonlocal etag, not_modified, start_forwarded

            if message["type"] == "http.response.start":
                response_status = message["status"]
                response_headers = list(message.get("headers", []))
                buffer_response = (
                    200 <= response_status < 300
                    and _is_cacheable(response_headers)
                    and not any(name.lower() == b"etag" for name, _ in response_headers)
                )
                if not buffer_response:
                    start_forwarded = True
                    await send(message)
                    return
                return

            if message["type"] != "http.response.body" or not buffer_response:
                await send(message)
                return

            if start_forwarded:
                await send(message)
                return

            body = message.get("body", b"")
            if etag is None:
                remaining = max(0, self.max_body_bytes - len(body_prefix))
                if remaining > 0:
                    body_prefix.extend(body[:remaining])

                content_length = _header_value(response_headers, b"content-length")
                etag = _compute_etag(bytes(body_prefix), content_length)
                not_modified = _if_none_match_matches(if_none_match, etag)

                if not_modified:
                    logger.info("ETag match, returning 304", path=scope.get("path", ""), etag=etag)
                    headers = [(b"etag", etag.encode("ascii"))]
                    for name in (b"x-correlation-id", b"cache-control", b"vary"):
                        value = _header_value(response_headers, name)
                        if value is not None:
                            headers.append((name, value.encode("latin-1")))
                    await send({"type": "http.response.start", "status": 304, "headers": headers})
                    await send({"type": "http.response.body", "body": b"", "more_body": False})
                    return

                headers = response_headers + [(b"etag", etag.encode("ascii"))]
                await send(
                    {"type": "http.response.start", "status": response_status or 200, "headers": headers}
                )
                start_forwarded = True

            await send(message)

        await self.app(scope, receive, send_with_etag)
