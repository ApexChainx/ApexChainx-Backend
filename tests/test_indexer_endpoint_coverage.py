"""Coverage for app.api.v1.endpoints.indexer (health probe and read endpoints)."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.coded_errors import CodedHTTPException
from app.api.v1.endpoints import indexer as mod
from app.core.security import require_engineer
from app.db.session import get_db

HASH = "a" * 64


def _report(status: str) -> dict:
    return {
        "status": status,
        "reason": None,
        "observed_at": "2026-01-01T00:00:00Z",
        "last_attempt_at": None,
        "last_success_at": None,
        "lag_seconds": None,
        "max_lag_seconds": 60,
        "consecutive_failures": 0,
        "last_error": None,
        "last_inserted": 0,
        "components": {"database": {"status": status, "details": {}}},
    }


def _row(i: int = 1):
    return SimpleNamespace(
        id=f"txn-{i}",
        transaction_hash=HASH,
        type="payment",
        amount=10,
        asset_code="USDC",
        from_address="GFROM",
        to_address="GTO",
        status="confirmed",
        outage_id=None,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        confirmed_at=None,
    )


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(mod.router, prefix="/indexer")
    app.dependency_overrides[require_engineer] = lambda: SimpleNamespace(id="u1")
    app.dependency_overrides[get_db] = lambda: object()
    return TestClient(app)


def _patch_health(monkeypatch, status: str):
    monkeypatch.setattr(mod, "get_state_store", lambda: SimpleNamespace(load=lambda: {}))
    monkeypatch.setattr(mod, "_database_status", lambda: (status != "down", None))
    monkeypatch.setattr(mod, "build_indexer_health", lambda state, **kw: _report(status))


def test_health_ok_returns_200(monkeypatch):
    _patch_health(monkeypatch, "ok")
    resp = _client().get("/indexer/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_health_degraded_stays_200(monkeypatch):
    _patch_health(monkeypatch, "degraded")
    resp = _client().get("/indexer/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "degraded"


def test_health_down_returns_503(monkeypatch):
    _patch_health(monkeypatch, "down")
    resp = _client().get("/indexer/health")
    assert resp.status_code == 503
    assert resp.json()["status"] == "down"


def test_database_status_reports_failure_without_raising(monkeypatch):
    class _Engine:
        def connect(self):
            raise RuntimeError("db gone")

    monkeypatch.setattr(mod, "engine", _Engine())
    ok, err = mod._database_status()
    assert ok is False
    assert "RuntimeError" in err


def test_list_transactions_empty(monkeypatch):
    class _Repo:
        def __init__(self, db):
            pass

        def list_indexed(self, **kw):
            return []

    monkeypatch.setattr(mod, "TxIndexerRepository", _Repo)
    resp = _client().get("/indexer/transactions")
    assert resp.status_code == 200
    assert resp.json() == {"items": [], "next_cursor": None, "has_more": False}


def test_list_transactions_limit_validation():
    assert _client().get("/indexer/transactions?limit=0").status_code == 422
    assert _client().get("/indexer/transactions?offset=-1").status_code == 422


def test_get_transaction_not_found(monkeypatch):
    class _Repo:
        def __init__(self, db):
            pass

        def get_by_hash(self, h):
            return None

    monkeypatch.setattr(mod, "TxIndexerRepository", _Repo)
    resp = _client().get(f"/indexer/transactions/{HASH}")
    assert resp.status_code == 404


def test_get_transaction_found(monkeypatch):
    class _Repo:
        def __init__(self, db):
            pass

        def get_by_hash(self, h):
            return _row()

    monkeypatch.setattr(mod, "TxIndexerRepository", _Repo)
    resp = _client().get(f"/indexer/transactions/{HASH}")
    assert resp.status_code == 200
    assert resp.json()["id"] == "txn-1"


def test_page_from_rows_without_more():
    page = mod._page_from_rows([_row(1)], limit=5)
    assert page.has_more is False
    assert page.next_cursor is None
    assert len(page.items) == 1


def test_page_from_rows_with_more_sets_cursor():
    page = mod._page_from_rows([_row(1), _row(2)], limit=1)
    assert page.has_more is True
    assert page.next_cursor
    assert len(page.items) == 1


def test_decode_after_cursor_none_and_invalid(monkeypatch):
    assert mod._decode_after_cursor(None) is None
    monkeypatch.setattr(mod, "decode_cursor", lambda c: None)
    with pytest.raises(CodedHTTPException) as exc:
        mod._decode_after_cursor("garbage")
    assert exc.value.status_code == 422
