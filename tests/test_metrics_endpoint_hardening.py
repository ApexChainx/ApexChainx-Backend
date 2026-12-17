"""Regression tests for the metrics endpoint response shape and visibility."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import metrics as metrics_endpoint
from app.core.security import require_engineer
from app.db.session import get_db

SAMPLE = {
    "timestamp": "2026-01-01T00:00:00+00:00",
    "counters": {
        "requests_total": 3.0,
        'webhook_delivery_total{status="ok"}': 2.0,
    },
    "gauges": {"active_connections": 4.0},
    "histograms": {
        "sla_duration_seconds": {
            "count": 2,
            "sum": 1.5,
            "min": 0.5,
            "max": 1.0,
            "avg": 0.75,
            "latest": "2026-01-01T00:00:00+00:00",
            "window_samples": 2,
        }
    },
    "histogram_buckets": {"sla_duration_seconds": {0.1: 1, 1.0: 2}},
    "timers": {},
    "timer_buckets": {},
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(metrics_endpoint.metrics, "get_metrics_summary", lambda: SAMPLE)
    app = FastAPI()
    app.include_router(metrics_endpoint.router)
    app.dependency_overrides[require_engineer] = lambda: {"id": "engineer-1"}
    with TestClient(app) as test_client:
        yield test_client


def test_json_metrics_response_shape(client):
    response = client.get("/metrics")

    assert response.status_code == 200
    body = response.json()
    assert body["timestamp"] == SAMPLE["timestamp"]
    assert body["counters"] == SAMPLE["counters"]
    assert body["gauges"] == SAMPLE["gauges"]
    assert body["histograms"]["sla_duration_seconds"]["count"] == 2
    assert set(body) >= {"timestamp", "counters", "gauges", "histograms", "timers"}


def test_prometheus_response_exposes_counters_gauges_and_buckets(client):
    response = client.get("/metrics/prometheus")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    text = response.text
    assert "# HELP requests_total Total number of requests" in text
    assert "# TYPE requests_total counter" in text
    assert "requests_total 3.0" in text
    assert 'webhook_delivery_total{status="ok"} 2.0' in text
    assert "# TYPE active_connections gauge" in text
    assert "active_connections 4.0" in text
    assert "# TYPE sla_duration_seconds histogram" in text
    assert 'sla_duration_seconds_bucket{le="0.1"} 1' in text
    assert 'sla_duration_seconds_bucket{le="+Inf"} 2' in text
    assert text.endswith("\n")


def test_metrics_endpoint_requires_authentication(monkeypatch):
    monkeypatch.setattr(metrics_endpoint.metrics, "get_metrics_summary", lambda: SAMPLE)
    app = FastAPI()
    app.include_router(metrics_endpoint.router)
    app.dependency_overrides[get_db] = lambda: None

    with TestClient(app) as client:
        assert client.get("/metrics").status_code == 401
        assert client.get("/metrics/prometheus").status_code == 401
