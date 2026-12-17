#!/usr/bin/env python3
"""Seed deterministic demo data (outages, SLA results, payments) for local use.

Usage:
    python scripts/seed_data.py [--dry-run] [--reset] [--force]

Behaviour:
- Creates a fixed set of sample outages, SLA results, and payments. IDs and
  timestamps are fixed so repeated runs and demos are reproducible.
- The script is idempotent: existing seed rows are skipped.
- ``--reset`` deletes only rows whose outage ID starts with ``seed-outage-``
  (and their SLA results and payments) before seeding again.
- Refuses to run when ENVIRONMENT is ``production`` or ``prod`` unless
  ``--force`` is passed.

Security/operational notes:
- Uses the configured DATABASE_URL. Only seed rows are modified.
- Never prints credentials from DATABASE_URL.
- Run after ``alembic upgrade head``.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.orm.outage import OutageORM  # noqa: E402
from app.models.orm.payment import PaymentTransactionORM  # noqa: E402
from app.models.orm.sla import SLAResultORM  # noqa: E402
from app.services.sla import SLACalculator  # noqa: E402

SEED_OUTAGE_PREFIX = "seed-outage-"

SEED_OUTAGES = [
    {
        "id": "seed-outage-001",
        "site_name": "Lagos Tower Alpha",
        "site_id": "SITE-LAG-001",
        "severity": "critical",
        "status": "open",
        "detected_at": "2026-01-15T08:00:00+00:00",
        "resolved_at": None,
        "mttr_minutes": None,
        "description": "Power failure at primary tower; backup battery active.",
        "affected_services": ["4G", "5G"],
        "affected_subscribers": 1500,
        "assigned_to": "seed-engineer@example.com",
        "created_by": "seed-demo",
        "location": {"latitude": 6.5244, "longitude": 3.3792},
    },
    {
        "id": "seed-outage-002",
        "site_name": "Abuja Tower Bravo",
        "site_id": "SITE-ABJ-002",
        "severity": "medium",
        "status": "open",
        "detected_at": "2026-01-16T09:30:00+00:00",
        "resolved_at": None,
        "mttr_minutes": None,
        "description": "Intermittent backhaul packet loss on microwave link.",
        "affected_services": ["4G"],
        "affected_subscribers": 400,
        "assigned_to": "seed-engineer@example.com",
        "created_by": "seed-demo",
        "location": {"latitude": 9.0765, "longitude": 7.3986},
    },
    {
        "id": "seed-outage-003",
        "site_name": "Nairobi Tower Charlie",
        "site_id": "SITE-NBO-003",
        "severity": "critical",
        "status": "resolved",
        "detected_at": "2026-01-10T10:00:00+00:00",
        "resolved_at": "2026-01-10T10:10:00+00:00",
        "mttr_minutes": 10,
        "description": "Fiber cut restored ahead of SLA threshold.",
        "affected_services": ["4G", "5G", "Fiber"],
        "affected_subscribers": 2000,
        "assigned_to": "seed-engineer@example.com",
        "created_by": "seed-demo",
        "location": {"latitude": -1.2921, "longitude": 36.8219},
    },
    {
        "id": "seed-outage-004",
        "site_name": "Accra Tower Delta",
        "site_id": "SITE-ACC-004",
        "severity": "critical",
        "status": "resolved",
        "detected_at": "2026-01-11T14:00:00+00:00",
        "resolved_at": "2026-01-11T14:35:00+00:00",
        "mttr_minutes": 35,
        "description": "Generator failure delayed restoration past threshold.",
        "affected_services": ["4G", "5G"],
        "affected_subscribers": 1200,
        "assigned_to": "seed-engineer@example.com",
        "created_by": "seed-demo",
        "location": {"latitude": 5.6037, "longitude": -0.1870},
    },
    {
        "id": "seed-outage-005",
        "site_name": "Kigali Tower Echo",
        "site_id": "SITE-KGL-005",
        "severity": "high",
        "status": "resolved",
        "detected_at": "2026-01-12T07:00:00+00:00",
        "resolved_at": "2026-01-12T07:25:00+00:00",
        "mttr_minutes": 25,
        "description": "Router card replaced within SLA window.",
        "affected_services": ["4G"],
        "affected_subscribers": 700,
        "assigned_to": "seed-engineer@example.com",
        "created_by": "seed-demo",
        "location": {"latitude": -1.9441, "longitude": 30.0619},
    },
    {
        "id": "seed-outage-006",
        "site_name": "Dakar Tower Foxtrot",
        "site_id": "SITE-DKR-006",
        "severity": "low",
        "status": "resolved",
        "detected_at": "2026-01-13T12:00:00+00:00",
        "resolved_at": "2026-01-13T14:30:00+00:00",
        "mttr_minutes": 150,
        "description": "Antenna maintenance ran past the low-severity threshold.",
        "affected_services": ["4G"],
        "affected_subscribers": 150,
        "assigned_to": "seed-engineer@example.com",
        "created_by": "seed-demo",
        "location": {"latitude": 14.7167, "longitude": -17.4677},
    },
]


def _parse_dt(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def _target_database_label() -> str:
    parsed = urlparse(settings.DATABASE_URL)
    host = parsed.hostname or "unknown-host"
    port = f":{parsed.port}" if parsed.port else ""
    name = (parsed.path or "").lstrip("/") or "unknown-db"
    return f"{host}{port}/{name}"


def seed_data(db, *, reset: bool = False) -> dict[str, int]:
    """Insert deterministic seed rows and return counts."""
    if reset:
        seed_outage_ids = [item["id"] for item in SEED_OUTAGES]
        db.query(PaymentTransactionORM).filter(
            PaymentTransactionORM.outage_id.in_(seed_outage_ids)
        ).delete(synchronize_session=False)
        db.query(SLAResultORM).filter(
            SLAResultORM.outage_id.in_(seed_outage_ids)
        ).delete(synchronize_session=False)
        db.query(OutageORM).filter(
            OutageORM.id.in_(seed_outage_ids)
        ).delete(synchronize_session=False)
        db.commit()

    counts = {"outages": 0, "sla_results": 0, "payments": 0, "skipped_outages": 0}

    for index, item in enumerate(SEED_OUTAGES):
        existing = db.query(OutageORM).filter(OutageORM.id == item["id"]).first()
        if existing:
            counts["skipped_outages"] += 1
            continue

        outage = OutageORM(
            id=item["id"],
            site_name=item["site_name"],
            site_id=item["site_id"],
            severity=item["severity"],
            status=item["status"],
            detected_at=_parse_dt(item["detected_at"]),
            resolved_at=_parse_dt(item["resolved_at"]),
            mttr_minutes=item["mttr_minutes"],
            description=item["description"],
            affected_services=list(item["affected_services"]),
            affected_subscribers=item["affected_subscribers"],
            assigned_to=item["assigned_to"],
            created_by=item["created_by"],
            location=item["location"],
            created_at=_parse_dt(item["detected_at"]),
            updated_at=_parse_dt(item["resolved_at"] or item["detected_at"]),
        )
        db.add(outage)
        counts["outages"] += 1

        if item["mttr_minutes"] is None:
            continue

        sla = SLACalculator.calculate(
            outage_id=item["id"],
            severity=item["severity"],
            mttr_minutes=item["mttr_minutes"],
        )
        sla_created_at = _parse_dt(item["resolved_at"]) or _parse_dt(item["detected_at"])
        sla_orm = SLAResultORM(
            outage_id=sla.outage_id,
            status=sla.status,
            mttr_minutes=sla.mttr_minutes,
            threshold_minutes=sla.threshold_minutes,
            amount=sla.amount,
            payment_type=sla.payment_type,
            rating=sla.rating,
            policy_version=sla.policy_version,
            threshold_source=sla.threshold_source,
            reason_code=sla.reason_code,
            decision_trace=sla.decision_trace,
            is_latest=True,
            created_at=sla_created_at,
        )
        db.add(sla_orm)
        db.flush()
        counts["sla_results"] += 1

        payment_status = "pending" if index == len(SEED_OUTAGES) - 1 else "confirmed"
        payment = PaymentTransactionORM(
            id=f"pay-{item['id']}",
            transaction_hash=f"seed-tx-{item['id']}",
            type=sla.payment_type,
            amount=abs(float(sla.amount)),
            asset_code=settings.PAYMENT_ASSET_CODE,
            from_address=settings.PAYMENT_FROM_ADDRESS,
            to_address=settings.PAYMENT_TO_ADDRESS,
            status=payment_status,
            outage_id=item["id"],
            sla_result_id=sla_orm.id,
            created_at=sla_created_at,
            confirmed_at=sla_created_at if payment_status == "confirmed" else None,
            retry_count=0,
        )
        db.add(payment)
        counts["payments"] += 1

    db.commit()
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed deterministic demo data")
    parser.add_argument("--dry-run", action="store_true", help="Show the plan without writing")
    parser.add_argument("--reset", action="store_true", help="Delete seed rows, then reseed")
    parser.add_argument("--force", action="store_true", help="Allow running in production")
    args = parser.parse_args(argv)

    environment = os.getenv("ENVIRONMENT", settings.ENVIRONMENT).lower()
    if environment in {"production", "prod"} and not args.force:
        print(
            "ERROR: Refusing to seed a production environment. "
            "Set ENVIRONMENT=local or pass --force to override.",
            file=sys.stderr,
        )
        return 2

    print(f"Target database: {_target_database_label()} (environment={environment})")
    if args.dry_run:
        resolved = sum(1 for item in SEED_OUTAGES if item["mttr_minutes"] is not None)
        print(
            f"Dry run: would seed {len(SEED_OUTAGES)} outages, "
            f"{resolved} SLA results, {resolved} payments "
            f"(reset={args.reset})."
        )
        return 0

    with SessionLocal() as db:
        counts = seed_data(db, reset=args.reset)

    print(
        "Seed complete: "
        f"{counts['outages']} outages, {counts['sla_results']} SLA results, "
        f"{counts['payments']} payments created; "
        f"{counts['skipped_outages']} existing outages skipped."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
