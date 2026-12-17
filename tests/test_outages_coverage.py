"""Coverage tests for app/api/v1/endpoints/outages.py (isolated app, mocked DB/auth)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import outages as module
from app.core.security import require_admin, require_engineer
from app.db.session import get_db


@pytest.fixture
def db():
    return MagicMock()


@pytest.fixture
def anon_client(db):
    app = FastAPI()
    app.include_router(module.router, prefix="/outages")
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


@pytest.fixture
def client(db):
    app = FastAPI()
    app.include_router(module.router, prefix="/outages")
    user = SimpleNamespace(id="u1", email="t@example.com", role="admin")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_admin] = lambda: user
    app.dependency_overrides[require_engineer] = lambda: user
    return TestClient(app)


def test_get_outage_requires_auth(anon_client):
    assert anon_client.get("/outages/abc").status_code == 401


def test_get_outage_rejects_non_bearer_header(anon_client):
    r = anon_client.get("/outages/abc", headers={"Authorization": "Basic xyz"})
    assert r.status_code == 401


def test_get_outage_not_found(client, monkeypatch):
    repo = MagicMock()
    repo.get.return_value = None
    monkeypatch.setattr(module, "OutageRepository", lambda _db: repo)
    r = client.get("/outages/missing-id")
    assert r.status_code == 404
    repo.get.assert_called_once_with("missing-id")


@pytest.mark.parametrize("query", ["page=0", "page_size=0", "page_size=101"])
def test_list_violations_validation_errors(client, query):
    assert client.get(f"/outages/violations?{query}").status_code == 422


def test_list_outages_invalid_severity_is_422(client):
    assert client.get("/outages/?severity=not-a-severity").status_code == 422


def test_create_outage_missing_body_is_422(client):
    assert client.post("/outages/", json={}).status_code == 422
