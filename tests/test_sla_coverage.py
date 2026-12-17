"""Coverage tests for app/api/v1/endpoints/sla.py (isolated app, mocked DB/auth)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import sla as module
from app.core.security import require_admin, require_engineer
from app.db.session import get_db


@pytest.fixture
def db():
    return MagicMock()


@pytest.fixture
def anon_client(db):
    app = FastAPI()
    app.include_router(module.router, prefix="/sla")
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


@pytest.fixture
def client(db):
    app = FastAPI()
    app.include_router(module.router, prefix="/sla")
    user = SimpleNamespace(id="u1", email="t@example.com", role="admin")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_admin] = lambda: user
    app.dependency_overrides[require_engineer] = lambda: user
    return TestClient(app)


def test_config_requires_auth(anon_client):
    assert anon_client.get("/sla/config").status_code == 401


def test_get_all_config_ok(client):
    assert client.get("/sla/config").status_code == 200


def test_get_all_config_with_hashes_ok(client):
    assert client.get("/sla/config?include_hashes=true").status_code == 200


def test_config_unknown_severity_is_404(client):
    assert client.get("/sla/config/definitely-not-a-severity").status_code == 404


def test_trends_days_out_of_range_is_422(client):
    assert client.get("/sla/analytics/trends?days=0").status_code == 422
    assert client.get("/sla/analytics/trends?days=91").status_code == 422


def test_trends_invalid_bucket_is_400(client):
    assert client.get("/sla/analytics/trends?bucket=century").status_code == 400


def test_trends_export_days_out_of_range_is_422(client):
    assert client.get("/sla/analytics/trends/export?days=366").status_code == 422
