import importlib.util
import json
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"scripts_{name}", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_seed_outages_are_deterministic_and_valid():
    seed = _load_script("seed_data")
    ids = [item["id"] for item in seed.SEED_OUTAGES]
    assert len(ids) == len(set(ids))
    assert all(outage_id.startswith("seed-outage-") for outage_id in ids)
    for item in seed.SEED_OUTAGES:
        if item["status"] == "resolved":
            assert item["mttr_minutes"] is not None
            assert item["resolved_at"] is not None
        else:
            assert item["mttr_minutes"] is None


def test_smoke_run_passes_against_expected_api_contract():
    smoke = _load_script("smoke_test")
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        route = request.url.path
        calls.append((request.method, route))
        if route == "/health/liveness":
            return httpx.Response(200, json={"status": "ok"})
        if route == "/health/readiness":
            return httpx.Response(
                200,
                json={"status": "ok", "dependencies": {"database": "ok", "celery": "ok"}},
            )
        if route == "/api/v1/auth/register":
            return httpx.Response(201, json={"id": "user-1"})
        if route == "/api/v1/auth/login":
            return httpx.Response(200, json={"access_token": "token", "refresh_token": "r"})
        if route == "/api/v1/auth/me":
            return httpx.Response(200, json={"id": "user-1", "email": "smoke@example.com"})
        if route == "/api/v1/outages/" and request.method == "POST":
            body = json.loads(request.content)
            return httpx.Response(200, json={"id": body["id"], "status": "open"})
        if route == "/api/v1/outages/" and request.method == "GET":
            return httpx.Response(200, json={"items": [], "total": 0, "page": 1, "page_size": 5})
        if route.startswith("/api/v1/outages/"):
            return httpx.Response(200, json={"id": route.rsplit("/", 1)[-1]})
        if route == "/api/v1/sla/config":
            return httpx.Response(200, json={"high": {"threshold_minutes": 30}})
        if route == "/api/v1/sla/calculate":
            return httpx.Response(200, json={"status": "met", "payment_type": "reward"})
        if route == "/api/v1/sla/analytics/dashboard":
            return httpx.Response(200, json={"total_outages": 0})
        return httpx.Response(404, json={"detail": "not found"})

    client = httpx.Client(base_url="http://smoke.test", transport=httpx.MockTransport(handler))
    messages = []
    smoke.run_smoke(
        client,
        email="smoke@example.com",
        password="StrongPass!123",
        reporter=messages.append,
    )

    assert any(message.startswith("PASS health") for message in messages)
    assert any(message.startswith("PASS auth") for message in messages)
    assert any(message.startswith("PASS outage_create_and_read") for message in messages)
    assert any(message.startswith("PASS sla_compute_and_read") for message in messages)
    assert ("POST", "/api/v1/outages/") in calls


def test_smoke_run_fails_when_readiness_is_degraded():
    smoke = _load_script("smoke_test")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health/liveness":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path == "/health/readiness":
            return httpx.Response(
                200,
                json={"status": "degraded", "dependencies": {"database": "down", "celery": "down"}},
            )
        return httpx.Response(404, json={"detail": "not found"})

    client = httpx.Client(base_url="http://smoke.test", transport=httpx.MockTransport(handler))
    with pytest.raises(smoke.SmokeFailure):
        smoke.run_smoke(client, reporter=lambda _: None)
