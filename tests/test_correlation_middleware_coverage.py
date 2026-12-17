"""Coverage for app.middleware.correlation.CorrelationMiddleware (ASGI)."""

import asyncio

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.middleware.correlation import CorrelationMiddleware, _hash_value


def _client() -> TestClient:
    app = FastAPI()
    app.add_middleware(CorrelationMiddleware)

    @app.get("/ping")
    def ping(request: Request):
        return {"cid": request.state.correlation_id}

    @app.get("/boom")
    def boom():
        raise RuntimeError("kaboom")

    return TestClient(app, raise_server_exceptions=False)


def test_correlation_id_propagated_from_header():
    resp = _client().get("/ping", headers={"X-Correlation-ID": "abc-123"})
    assert resp.status_code == 200
    assert resp.headers["x-correlation-id"] == "abc-123"
    assert resp.json()["cid"] == "abc-123"


def test_correlation_id_generated_when_absent():
    resp = _client().get("/ping")
    assert resp.status_code == 200
    generated = resp.headers.get("x-correlation-id")
    assert generated
    assert resp.json()["cid"] == generated


def test_query_string_does_not_break_request():
    resp = _client().get("/ping?a=1&b=2", headers={"X-Correlation-ID": "q-1"})
    assert resp.status_code == 200
    assert resp.headers["x-correlation-id"] == "q-1"


def test_unhandled_exception_is_logged_and_reraised_as_500():
    resp = _client().get("/boom", headers={"X-Correlation-ID": "err-1"})
    assert resp.status_code == 500


def test_non_http_scope_passes_through():
    calls = []

    async def inner(scope, receive, send):
        calls.append(scope["type"])

    mw = CorrelationMiddleware(inner)
    asyncio.run(mw({"type": "lifespan"}, None, None))
    assert calls == ["lifespan"]


def test_hash_value_none_and_deterministic():
    assert _hash_value(None) is None
    assert _hash_value("x") == _hash_value("x")
    assert len(_hash_value("x")) == 16
    assert _hash_value("x") != _hash_value("y")
