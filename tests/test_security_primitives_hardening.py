"""Regression tests for password, token-hash and impersonation JWT primitives.

All fixtures are in-memory; no database, Redis or network service is used.
"""

import hashlib
import time

import jwt
import pytest
from fastapi import HTTPException

from app.core import security

SIGNING_SECRET = "unit-test-signing-secret-0123456789"


@pytest.fixture
def signing_secret(monkeypatch):
    monkeypatch.setattr(security.app_settings, "SECRET_KEY", SIGNING_SECRET)
    return SIGNING_SECRET


def _impersonation_token(secret: str, **claim_overrides):
    claims = {
        "sub": "user-1",
        "scope": "impersonate",
        "exp": int(time.time()) + 60,
    }
    claims.update(claim_overrides)
    return jwt.encode(claims, secret, algorithm="HS256")


def test_password_hashes_are_salted_and_verify_correctly():
    password = "S3curePass!"
    first = security.get_password_hash(password)
    second = security.get_password_hash(password)

    assert first != password
    assert first != second, "bcrypt must use a fresh salt per hash"
    assert security.verify_password(password, first)
    assert security.verify_password(password, second)
    assert not security.verify_password("wrong-password", first)


def test_hash_token_is_deterministic_sha256_hex():
    token = "a-sensitive-token"
    digest = security.hash_token(token)

    assert digest == hashlib.sha256(token.encode("utf-8")).hexdigest()
    assert len(digest) == 64
    assert digest != security.hash_token("another-token")


@pytest.mark.parametrize(
    ("password", "valid"),
    [
        ("Short1!", False),
        ("nouppercase1!", False),
        ("NOLOWERCASE1!", False),
        ("NoDigits!", False),
        ("NoSpecial1", False),
        ("StrongPass1!", True),
    ],
)
def test_password_policy_returns_a_boolean_for_each_rule(password, valid):
    assert bool(security.validate_password_policy(password)) is valid


def test_valid_impersonation_token_is_verified(signing_secret):
    payload = security._verify_impersonation_token(_impersonation_token(signing_secret))

    assert payload is not None
    assert payload["sub"] == "user-1"
    assert payload["scope"] == "impersonate"


def test_expired_impersonation_token_is_rejected(signing_secret):
    token = _impersonation_token(signing_secret, exp=int(time.time()) - 10)
    assert security._verify_impersonation_token(token) is None


def test_wrong_scope_is_rejected(signing_secret):
    token = _impersonation_token(signing_secret, scope="access")
    assert security._verify_impersonation_token(token) is None


def test_bad_signature_is_rejected(signing_secret):
    token = _impersonation_token("a-different-signing-key")
    assert security._verify_impersonation_token(token) is None


def test_malformed_and_missing_claim_tokens_are_rejected(signing_secret):
    assert security._verify_impersonation_token("not-a-jwt") is None

    missing_scope = jwt.encode(
        {"sub": "user-1", "exp": int(time.time()) + 60},
        signing_secret,
        algorithm="HS256",
    )
    assert security._verify_impersonation_token(missing_scope) is None


def test_bearer_header_extraction_contract():
    assert security._extract_bearer_token("Bearer abc.def.ghi") == "abc.def.ghi"

    with pytest.raises(HTTPException) as missing:
        security._extract_bearer_token(None)
    assert missing.value.status_code == 401
    assert missing.value.detail == "Missing Authorization header"

    with pytest.raises(HTTPException) as invalid:
        security._extract_bearer_token("Basic abc")
    assert invalid.value.status_code == 401
    assert invalid.value.detail == "Invalid Authorization header"
