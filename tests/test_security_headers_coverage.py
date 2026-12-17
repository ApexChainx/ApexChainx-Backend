import asyncio

from app.core.config import settings
from app.middleware.security_headers import SecurityHeadersMiddleware


async def _inner_app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": [(b"x-frame-options", b"SAMEORIGIN")]})
    await send({"type": "http.response.body", "body": b"ok"})


def _run(scope):
    sent = []

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)

    asyncio.run(SecurityHeadersMiddleware(_inner_app)(scope, receive, send))
    return sent


def _headers(sent):
    start = [m for m in sent if m["type"] == "http.response.start"][0]
    return {k.lower(): v for k, v in start["headers"]}


def test_adds_core_headers_and_overrides_existing(monkeypatch):
    monkeypatch.setattr(settings, "SECURITY_HEADERS_ENABLED", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    h = _headers(_run({"type": "http", "method": "GET", "path": "/x"}))
    assert h[b"x-content-type-options"] == b"nosniff"
    assert h[b"x-frame-options"] == b"DENY"
    assert h[b"referrer-policy"] == b"no-referrer"
    assert h[b"content-security-policy"] == b"default-src 'none'; frame-ancestors 'none'"
    assert b"strict-transport-security" in h


def test_hsts_skipped_in_local(monkeypatch):
    monkeypatch.setattr(settings, "SECURITY_HEADERS_ENABLED", True)
    monkeypatch.setattr(settings, "ENVIRONMENT", "local")
    h = _headers(_run({"type": "http", "method": "GET", "path": "/x"}))
    assert b"strict-transport-security" not in h


def test_options_preflight_untouched(monkeypatch):
    monkeypatch.setattr(settings, "SECURITY_HEADERS_ENABLED", True)
    h = _headers(_run({"type": "http", "method": "OPTIONS", "path": "/x"}))
    assert b"x-content-type-options" not in h


def test_disabled_passthrough(monkeypatch):
    monkeypatch.setattr(settings, "SECURITY_HEADERS_ENABLED", False)
    h = _headers(_run({"type": "http", "method": "GET", "path": "/x"}))
    assert b"x-content-type-options" not in h
    assert h[b"x-frame-options"] == b"SAMEORIGIN"


def test_swagger_permissive_csp(monkeypatch):
    monkeypatch.setattr(settings, "SECURITY_HEADERS_ENABLED", True)
    monkeypatch.setattr(settings, "SECURITY_CSP_SWAGGER_PERMISSIVE", True)
    h = _headers(_run({"type": "http", "method": "GET", "path": "/docs"}))
    assert b"'unsafe-inline'" in h[b"content-security-policy"]
    h = _headers(_run({"type": "http", "method": "GET", "path": "/other"}))
    assert h[b"content-security-policy"].startswith(b"default-src 'none'")


def test_non_http_scope_passthrough():
    calls = []

    async def inner(scope, receive, send):
        calls.append(scope["type"])

    async def noop(*a):
        return None

    asyncio.run(SecurityHeadersMiddleware(inner)({"type": "lifespan"}, noop, noop))
    assert calls == ["lifespan"]
