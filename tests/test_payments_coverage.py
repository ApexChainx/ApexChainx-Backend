"""Coverage tests for app/api/v1/endpoints/payments.py (isolated app, mocked DB/auth)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import payments as module
from app.core.security import require_admin, require_engineer
from app.db.session import get_db


@pytest.fixture
def db():
    return MagicMock()


@pytest.fixture
def anon_client(db):
    app = FastAPI()
    app.include_router(module.router, prefix="/payments")
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


@pytest.fixture
def client(db):
    app = FastAPI()
    app.include_router(module.router, prefix="/payments")
    user = SimpleNamespace(id="u1", email="t@example.com", role="admin")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_admin] = lambda: user
    app.dependency_overrides[require_engineer] = lambda: user
    return TestClient(app)


def test_ping_is_public(anon_client):
    r = anon_client.get("/payments/ping")
    assert r.status_code == 200
    assert r.json() == {"message": "payments ok"}


def test_get_payment_requires_auth(anon_client):
    assert anon_client.get("/payments/tx-1").status_code == 401


def test_get_payment_not_found(client, monkeypatch):
    repo = MagicMock()
    repo.get.return_value = None
    monkeypatch.setattr(module, "PaymentRepository", lambda _db: repo)
    assert client.get("/payments/tx-missing").status_code == 404
    repo.get.assert_called_once_with("tx-missing")


@pytest.mark.parametrize("query", ["page=0", "page_size=0", "page_size=101", "limit=0", "limit=101"])
def test_list_payments_pagination_validation(client, query):
    assert client.get(f"/payments/?{query}").status_code == 422


def test_list_payments_invalid_sort_field_is_422(client):
    assert client.get("/payments/?sort_by=bogus").status_code == 422


def test_list_payments_invalid_date_is_422(client):
    assert client.get("/payments/?date_from=not-a-date").status_code == 422


def test_reconcile_missing_body_is_422(client):
    assert client.post("/payments/tx-1/reconcile", json={}).status_code == 422
