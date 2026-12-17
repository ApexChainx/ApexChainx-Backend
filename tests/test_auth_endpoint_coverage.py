"""Coverage for app.api.v1.endpoints.auth (register/login/refresh/logout)."""

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.coded_errors import CodedHTTPException
from app.api.v1.endpoints import auth as mod
from app.db.session import get_db

USER = {
    "id": "u1",
    "email": "user@example.com",
    "full_name": "User One",
    "role": "engineer",
    "stellar_wallet": None,
    "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat(),
}
SESSION = {"access_token": "a", "refresh_token": "r", "token_type": "bearer", "expires_in": 3600, "user": USER}
CREDS = {"email": "user@example.com", "password": "Password123!"}


@pytest.fixture
def client(monkeypatch):
    store = MagicMock()
    detector = MagicMock()
    detector.detect_stuffing.return_value = False
    detector.is_account_locked.return_value = False
    detector.is_ip_flagged.return_value = False
    limiter = MagicMock()
    limiter.is_allowed.return_value = True
    monkeypatch.setattr(mod, "AuthStore", store)
    monkeypatch.setattr(mod, "credential_stuffing_detector", detector)
    monkeypatch.setattr(mod, "rate_limiter", limiter)
    app = FastAPI()
    app.include_router(mod.router, prefix="/auth")
    app.dependency_overrides[get_db] = lambda: object()
    c = TestClient(app, raise_server_exceptions=False)
    c.store, c.limiter = store, limiter
    return c


def test_register_success(client):
    client.store.register.return_value = USER
    resp = client.post("/auth/register", json={**CREDS, "full_name": "User One"})
    assert resp.status_code == 201
    assert resp.json()["email"] == "user@example.com"


def test_register_validation_error(client):
    assert client.post("/auth/register", json={"email": "not-an-email"}).status_code == 422


def test_register_existing_user_returns_400(client):
    client.store.register.side_effect = ValueError("User already exists")
    resp = client.post("/auth/register", json={**CREDS, "full_name": "User One"})
    assert resp.status_code == 400


def test_register_rate_limited_returns_429(client):
    client.limiter.is_allowed.return_value = False
    resp = client.post("/auth/register", json={**CREDS, "full_name": "User One"})
    assert resp.status_code == 429


def test_login_success(client):
    client.store.login.return_value = SESSION
    resp = client.post("/auth/login", json=CREDS)
    assert resp.status_code == 200
    assert resp.json()["access_token"] == "a"


def test_login_invalid_credentials_returns_401(client):
    client.store.login.side_effect = ValueError("Invalid credentials")
    assert client.post("/auth/login", json=CREDS).status_code == 401


def test_login_short_password_returns_422(client):
    assert client.post("/auth/login", json={"email": "user@example.com", "password": "x"}).status_code == 422


def test_login_ip_rate_limited_returns_429(client):
    client.limiter.is_allowed.return_value = False
    assert client.post("/auth/login", json=CREDS).status_code == 429


def test_login_credential_stuffing_returns_429(client, monkeypatch):
    mod.credential_stuffing_detector.detect_stuffing.return_value = True
    mod.credential_stuffing_detector.lockout_minutes.return_value = 15
    monkeypatch.setattr("app.services.audit_log.audit_log", MagicMock())
    assert client.post("/auth/login", json=CREDS).status_code == 429


def test_refresh_success(client):
    client.store.refresh.return_value = SESSION
    resp = client.post("/auth/refresh", json={"refresh_token": "r"})
    assert resp.status_code == 200


def test_refresh_invalid_token_returns_401(client):
    client.store.refresh.side_effect = ValueError("bad token")
    assert client.post("/auth/refresh", json={"refresh_token": "r"}).status_code == 401


def test_refresh_missing_body_returns_422(client):
    assert client.post("/auth/refresh", json={}).status_code == 422


def test_refresh_rate_limited_returns_429(client):
    client.limiter.is_allowed.return_value = False
    assert client.post("/auth/refresh", json={"refresh_token": "r"}).status_code == 429


def test_logout_success(client):
    resp = client.post("/auth/logout", headers={"Authorization": "Bearer tok"})
    assert resp.status_code == 200
    client.store.logout.assert_called_once()
    assert resp.json()["message"] == "Logged out successfully"


def test_logout_missing_header_returns_401(client):
    assert client.post("/auth/logout").status_code == 401


def test_logout_malformed_header_returns_401(client):
    assert client.post("/auth/logout", headers={"Authorization": "Basic abc"}).status_code == 401


def test_ping_and_health(client):
    assert client.get("/auth/ping").json() == {"message": "auth ok"}
    assert client.get("/auth/health").json() == {"service": "auth", "status": "ok"}


def test_extract_bearer_token_helper():
    assert mod._extract_bearer_token("Bearer abc") == "abc"
    with pytest.raises(CodedHTTPException):
        mod._extract_bearer_token(None)


def test_validate_email_param():
    assert mod._validate_email_param("  A@B.com ") == "a@b.com"
    with pytest.raises(CodedHTTPException):
        mod._validate_email_param("nope")


def test_get_client_ip_direct_connection(monkeypatch):
    monkeypatch.setattr(mod.settings, "TRUSTED_PROXY_COUNT", 0, raising=False)
    req = SimpleNamespace(client=SimpleNamespace(host="1.2.3.4"), headers={"X-Forwarded-For": "9.9.9.9"})
    assert mod._get_client_ip(req) == "1.2.3.4"
