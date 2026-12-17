"""Coverage for app.middleware.idempotency.IdempotencyMiddleware."""

import json

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from redis.exceptions import RedisError

from app.middleware.idempotency import IdempotencyMiddleware, _actor_key


class _Redis:
    def __init__(self, fail: bool = False) -> None:
        self.store: dict[str, str] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.fail = fail
        self.get_calls = 0

    def get(self, key):
        self.get_calls += 1
        if self.fail:
            raise RedisError("down")
        return self.store.get(key)

    def setex(self, key, ttl, value):
        if self.fail:
            raise RedisError("down")
        self.store[key] = value

    def delete(self, key):
        self.store.pop(key, None)

    def zadd(self, name, mapping):
        self.zsets.setdefault(name, {}).update(mapping)

    def zcard(self, name):
        return len(self.zsets.get(name, {}))

    def zrange(self, name, start, end):
        items = sorted(self.zsets.get(name, {}).items(), key=lambda kv: kv[1])
        keys = [k for k, _ in items]
        return keys[start : end + 1]

    def zrem(self, name, *members):
        for m in members:
            self.zsets.get(name, {}).pop(m, None)


def _build(redis):
    app = FastAPI()
    app.add_middleware(IdempotencyMiddleware, redis_client=redis, max_completed_keys=1000)
    counter = {"n": 0}

    @app.post("/things")
    async def create(payload: dict):
        counter["n"] += 1
        return {"n": counter["n"], "payload": payload}

    @app.post("/fail")
    async def fail():
        counter["n"] += 1
        raise HTTPException(status_code=503, detail="nope")

    @app.get("/things")
    async def read():
        return {"ok": True}

    return TestClient(app, raise_server_exceptions=False), counter


def test_duplicate_request_replays_stored_response():
    client, counter = _build(_Redis())
    h = {"Idempotency-Key": "k1"}
    first = client.post("/things", json={"a": 1}, headers=h)
    second = client.post("/things", json={"a": 1}, headers=h)
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json() == first.json()
    assert counter["n"] == 1


def test_same_key_different_payload_conflicts():
    client, _ = _build(_Redis())
    h = {"Idempotency-Key": "k2"}
    client.post("/things", json={"a": 1}, headers=h)
    resp = client.post("/things", json={"a": 2}, headers=h)
    assert resp.status_code == 409


def test_malformed_json_body_returns_400():
    client, _ = _build(_Redis())
    resp = client.post(
        "/things",
        content=b"{not json",
        headers={"Idempotency-Key": "k3", "Content-Type": "application/json"},
    )
    assert resp.status_code == 400


def test_no_key_header_skips_caching():
    redis = _Redis()
    client, counter = _build(redis)
    client.post("/things", json={"a": 1})
    client.post("/things", json={"a": 1})
    assert counter["n"] == 2
    assert redis.store == {}


def test_get_request_is_not_cached():
    redis = _Redis()
    client, _ = _build(redis)
    resp = client.get("/things", headers={"Idempotency-Key": "k4"})
    assert resp.status_code == 200
    assert redis.store == {}


def test_5xx_response_is_not_cached():
    redis = _Redis()
    client, counter = _build(redis)
    h = {"Idempotency-Key": "k5"}
    assert client.post("/fail", headers=h).status_code == 503
    assert client.post("/fail", headers=h).status_code == 503
    assert counter["n"] == 2
    assert redis.store == {}


def test_redis_failure_fails_open():
    client, counter = _build(_Redis(fail=True))
    resp = client.post("/things", json={"a": 1}, headers={"Idempotency-Key": "k6"})
    assert resp.status_code == 200
    assert counter["n"] == 1


def test_cache_keys_scoped_per_authorization_token():
    redis = _Redis()
    client, counter = _build(redis)
    body = {"a": 1}
    client.post("/things", json=body, headers={"Idempotency-Key": "k7", "Authorization": "Bearer one"})
    client.post("/things", json=body, headers={"Idempotency-Key": "k7", "Authorization": "Bearer two"})
    assert counter["n"] == 2
    assert len(redis.store) == 2
    for value in redis.store.values():
        assert json.loads(value)["status_code"] == 200


def test_actor_key_empty_without_auth_header():
    class _Req:
        headers = {}

    assert _actor_key(_Req()) == ""
