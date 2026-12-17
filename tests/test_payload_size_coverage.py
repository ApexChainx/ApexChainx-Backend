import asyncio
import json

from app.core.config import settings
from app.middleware.payload_size import PayloadSizeMiddleware


def _call(app, scope, bodies=(b"",)):
    sent = []
    queue = list(bodies)

    async def receive():
        chunk = queue.pop(0) if queue else b""
        return {"type": "http.request", "body": chunk, "more_body": bool(queue)}

    async def send(message):
        sent.append(message)

    asyncio.run(PayloadSizeMiddleware(app)(scope, receive, send))
    return sent


async def _ok_app(scope, receive, send):
    while True:
        msg = await receive()
        if not msg.get("more_body"):
            break
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


def _status(sent):
    return sent[0]["status"]


def test_content_length_over_limit_rejected(monkeypatch):
    monkeypatch.setattr(settings, "MAX_REQUEST_BODY_SIZE_BYTES", 10)
    scope = {"type": "http", "method": "POST", "path": "/x", "headers": [(b"content-length", b"11")]}
    sent = _call(_ok_app, scope)
    assert _status(sent) == 413
    body = json.loads(sent[1]["body"])
    assert body["status"] == 413
    assert body["error_code"] == "payload_too_large"
    assert body["correlation_id"]


def test_content_length_at_limit_accepted(monkeypatch):
    monkeypatch.setattr(settings, "MAX_REQUEST_BODY_SIZE_BYTES", 10)
    scope = {"type": "http", "method": "POST", "path": "/x", "headers": [(b"content-length", b"10")]}
    assert _status(_call(_ok_app, scope, [b"a" * 10])) == 200


def test_streamed_body_over_limit_rejected(monkeypatch):
    monkeypatch.setattr(settings, "MAX_REQUEST_BODY_SIZE_BYTES", 10)
    scope = {"type": "http", "method": "POST", "path": "/x", "headers": []}
    assert _status(_call(_ok_app, scope, [b"a" * 6, b"a" * 6])) == 413


def test_invalid_content_length_falls_back_to_streaming(monkeypatch):
    monkeypatch.setattr(settings, "MAX_REQUEST_BODY_SIZE_BYTES", 10)
    scope = {"type": "http", "method": "POST", "path": "/x", "headers": [(b"content-length", b"abc")]}
    assert _status(_call(_ok_app, scope, [b"abc"])) == 200


def test_get_skips_size_check(monkeypatch):
    monkeypatch.setattr(settings, "MAX_REQUEST_BODY_SIZE_BYTES", 1)
    scope = {"type": "http", "method": "GET", "path": "/x", "headers": [(b"content-length", b"999")]}
    assert _status(_call(_ok_app, scope)) == 200
