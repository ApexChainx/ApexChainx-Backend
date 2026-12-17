"""Coverage tests for app/api/v1/endpoints/webhooks.py (isolated app, mocked DB/auth)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import webhooks as module
from app.core.security import require_admin, require_engineer
from app.db.session import get_db


@pytest.fixture
def db():
    return MagicMock()


@pytest.fixture
def anon_client(db):
    app = FastAPI()
    app.include_router(module.router, prefix="")
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


@pytest.fixture
def client(db):
    app = FastAPI()
    app.include_router(module.router, prefix="")
    user = SimpleNamespace(id="u1", email="t@example.com", role="admin")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_admin] = lambda: user
    app.dependency_overrides[require_engineer] = lambda: user
    return TestClient(app)


WID = "11111111-1111-1111-1111-111111111111"
DID = "22222222-2222-2222-2222-222222222222"


def test_get_webhook_requires_auth(anon_client):
    assert anon_client.get(f"/webhooks/{WID}").status_code == 401


def test_rotate_secret_requires_auth(anon_client):
    assert anon_client.post(f"/webhooks/{WID}/rotate-secret").status_code == 401


def test_get_webhook_invalid_uuid_is_422(client):
    assert client.get("/webhooks/not-a-uuid").status_code == 422


def test_get_webhook_not_found(client, db):
    db.query.return_value.filter.return_value.first.return_value = None
    assert client.get(f"/webhooks/{WID}").status_code == 404


def test_rotate_secret_unknown_webhook_not_found(client, db):
    db.query.return_value.filter.return_value.first.return_value = None
    assert client.post(f"/webhooks/{WID}/rotate-secret").status_code == 404


def test_retry_delivery_invalid_delivery_uuid_is_422(client):
    assert client.post(f"/webhooks/{WID}/deliveries/nope/retry").status_code == 422


def test_dead_letter_limit_out_of_range_is_422(client):
    assert client.get(f"/webhooks/{WID}/dead-letter-deliveries?limit=0").status_code == 422
    assert client.get(f"/webhooks/{WID}/dead-letter-deliveries?limit=201").status_code == 422


def test_create_webhook_missing_body_is_422(client):
    assert client.post("/webhooks", json={}).status_code == 422
