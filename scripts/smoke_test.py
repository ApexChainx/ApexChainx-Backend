#!/usr/bin/env python3
"""Post-deploy smoke test for ApexChainx Backend.

Checks, in order:
1. Health: ``/health/liveness`` and ``/health/readiness``.
2. Auth: register (or reuse credentials), login, and ``/api/v1/auth/me``.
3. Outage create: ``POST /api/v1/outages/``.
4. Read paths: ``GET /api/v1/outages/{id}``, outage list, SLA config,
   and SLA analytics dashboard.
5. SLA compute: ``GET /api/v1/sla/calculate``.

Usage:
    python scripts/smoke_test.py --base-url https://api.example.com
    python scripts/smoke_test.py --base-url http://localhost:8000 \\
        --email smoke@example.com --password 'StrongPass!123'

Environment defaults:
    SMOKE_BASE_URL (default http://localhost:8000)
    SMOKE_EMAIL, SMOKE_PASSWORD (optional; a unique smoke user is created if absent)

Security/operational notes:
- Never prints passwords or access tokens.
- Creates one uniquely named outage per run; it is not deleted because the
  delete endpoint requires admin credentials. Use an admin account to remove
  ``smoke-*`` outages after the check if needed.
- Exit code is 0 only when every check passes.
"""
from __future__ import annotations

import argparse
import os
import sys
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

DEFAULT_BASE_URL = "http://localhost:8000"


class SmokeFailure(RuntimeError):
    """Raised when a smoke check does not meet expectations."""


def _expect(response: httpx.Response, expected: set[int], step: str) -> Any:
    if response.status_code not in expected:
        body = response.text[:500]
        raise SmokeFailure(
            f"{step} failed: expected status {sorted(expected)}, "
            f"got {response.status_code}. Body: {body}"
        )
    try:
        return response.json()
    except ValueError:
        return response.text


def check_health(client: httpx.Client, allow_degraded: bool = False) -> None:
    liveness = _expect(client.get("/health/liveness"), {200}, "liveness")
    if not isinstance(liveness, dict) or liveness.get("status") != "ok":
        raise SmokeFailure(f"liveness returned unexpected body: {liveness!r}")

    readiness_resp = client.get("/health/readiness")
    readiness = _expect(readiness_resp, {200}, "readiness")
    if not isinstance(readiness, dict):
        raise SmokeFailure(f"readiness returned unexpected body: {readiness!r}")
    if readiness.get("status") != "ok" and not allow_degraded:
        raise SmokeFailure(
            "readiness is degraded: "
            f"{readiness.get('dependencies')}. Use --allow-degraded to accept this."
        )


def authenticate(
    client: httpx.Client,
    *,
    email: str | None,
    password: str | None,
    role: str = "engineer",
) -> tuple[str, str]:
    """Return (access_token, email). Never log the password or token."""
    if not email or not password:
        # No reusable credentials provided: create a unique smoke account.
        email = f"smoke-{uuid.uuid4().hex[:10]}@example.com"
        password = "SmokeTest!1234"
        register_resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": password,
                "full_name": "Smoke Test",
                "role": role,
            },
        )
        _expect(register_resp, {200, 201}, "auth register")

    login = _expect(
        client.post("/api/v1/auth/login", json={"email": email, "password": password}),
        {200},
        "auth login",
    )
    token = login.get("access_token") if isinstance(login, dict) else None
    if not token:
        raise SmokeFailure("auth login did not return an access_token")

    me = _expect(
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}),
        {200},
        "auth me",
    )
    if not isinstance(me, dict) or "email" not in me:
        raise SmokeFailure(f"auth me returned unexpected body: {me!r}")

    return token, email


def create_outage_and_read(
    client: httpx.Client, *, token: str, outage_id: str
) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "id": outage_id,
        "site_name": "Smoke Test Site",
        "site_id": "SMOKE-SITE",
        "severity": "high",
        "status": "open",
        "detected_at": datetime.now(timezone.utc).isoformat(),
        "description": "Post-deploy smoke test outage.",
        "affected_services": ["smoke-test"],
        "affected_subscribers": 1,
        "assigned_to": "smoke-test@example.com",
        "created_by": "smoke-test",
    }
    created = _expect(
        client.post("/api/v1/outages/", json=payload, headers=headers),
        {200, 201},
        "create outage",
    )
    if not isinstance(created, dict) or created.get("id") != outage_id:
        raise SmokeFailure("created outage response did not contain the expected id")

    fetched = _expect(
        client.get(f"/api/v1/outages/{outage_id}", headers=headers),
        {200},
        "read outage",
    )
    if not isinstance(fetched, dict) or fetched.get("id") != outage_id:
        raise SmokeFailure("read outage returned unexpected body")

    listed = _expect(
        client.get("/api/v1/outages/", params={"page": 1, "page_size": 5}, headers=headers),
        {200},
        "list outages",
    )
    if not isinstance(listed, dict) or "items" not in listed:
        raise SmokeFailure("list outages returned unexpected body")


def check_sla_compute_and_reads(
    client: httpx.Client, *, token: str, outage_id: str
) -> None:
    headers = {"Authorization": f"Bearer {token}"}

    config = _expect(client.get("/api/v1/sla/config", headers=headers), {200}, "sla config")
    if not isinstance(config, dict) or "high" not in config:
        raise SmokeFailure("sla config did not contain the 'high' severity tier")

    calculated = _expect(
        client.get(
            "/api/v1/sla/calculate",
            params={"outage_id": outage_id, "severity": "high", "mttr_minutes": 10},
            headers=headers,
        ),
        {200},
        "sla calculate",
    )
    if not isinstance(calculated, dict):
        raise SmokeFailure("sla calculate returned unexpected body")
    if calculated.get("status") not in {"met", "violated"}:
        raise SmokeFailure(f"sla calculate returned invalid status: {calculated!r}")
    if calculated.get("payment_type") not in {"reward", "penalty"}:
        raise SmokeFailure(f"sla calculate returned invalid payment_type: {calculated!r}")

    dashboard = _expect(
        client.get("/api/v1/sla/analytics/dashboard", headers=headers),
        {200},
        "sla analytics dashboard",
    )
    if not isinstance(dashboard, dict) or "total_outages" not in dashboard:
        raise SmokeFailure("sla analytics dashboard returned unexpected body")


def run_smoke(
    client: httpx.Client,
    *,
    email: str | None = None,
    password: str | None = None,
    allow_degraded: bool = False,
    reporter: Callable[[str], None] = print,
) -> None:
    steps: list[tuple[str, Callable[[], None]]] = []

    steps.append(("health", lambda: check_health(client, allow_degraded=allow_degraded)))

    state: dict[str, str] = {}

    def auth_step() -> None:
        token, resolved_email = authenticate(client, email=email, password=password)
        state["token"] = token
        state["email"] = resolved_email

    steps.append(("auth", auth_step))
    outage_id = f"smoke-{uuid.uuid4().hex[:10]}"
    steps.append(
        (
            "outage_create_and_read",
            lambda: create_outage_and_read(client, token=state["token"], outage_id=outage_id),
        )
    )
    steps.append(
        (
            "sla_compute_and_read",
            lambda: check_sla_compute_and_reads(
                client, token=state["token"], outage_id=outage_id
            ),
        )
    )

    for name, step in steps:
        try:
            step()
        except SmokeFailure as exc:
            reporter(f"FAIL {name}: {exc}")
            raise
        reporter(f"PASS {name}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run post-deploy smoke checks")
    parser.add_argument(
        "--base-url",
        default=os.getenv("SMOKE_BASE_URL", DEFAULT_BASE_URL),
        help="Base URL of the running API",
    )
    parser.add_argument("--email", default=os.getenv("SMOKE_EMAIL"))
    parser.add_argument("--password", default=os.getenv("SMOKE_PASSWORD"))
    parser.add_argument("--timeout", type=float, default=15.0, help="Per-request timeout in seconds")
    parser.add_argument(
        "--allow-degraded",
        action="store_true",
        help="Pass readiness when dependencies report degraded",
    )
    args = parser.parse_args(argv)

    reporter = lambda message: print(message, flush=True)
    base_url = args.base_url.rstrip("/")
    try:
        with httpx.Client(
            base_url=base_url,
            timeout=args.timeout,
            follow_redirects=True,
        ) as client:
            run_smoke(
                client,
                email=args.email,
                password=args.password,
                allow_degraded=args.allow_degraded,
                reporter=reporter,
            )
    except SmokeFailure:
        reporter("Smoke test failed.")
        return 1
    except httpx.HTTPError as exc:
        reporter(f"Smoke test failed with HTTP error: {exc}")
        return 1

    reporter(f"Smoke test passed against {base_url}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
