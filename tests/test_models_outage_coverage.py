from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.models.outage import Outage, ResolveOutageRequest


def _data(**over):
    base = {
        "id": "o-1",
        "site_name": "Site A",
        "severity": "high",
        "status": "active",
        "detected_at": datetime(2024, 1, 1, 12, 0, tzinfo=UTC),
        "description": "Fiber cut",
        "affected_services": ["4G"],
    }
    base.update(over)
    return base


def test_valid_outage_defaults():
    o = Outage(**_data())
    assert o.resolved_at is None
    assert o.location is None
    assert o.detected_at.utcoffset() == timedelta(0)


def test_naive_detected_at_rejected():
    with pytest.raises(ValidationError):
        Outage(**_data(detected_at=datetime(2024, 1, 1, 12, 0)))


def test_naive_resolved_at_rejected():
    with pytest.raises(ValidationError):
        Outage(**_data(resolved_at=datetime(2024, 1, 1, 13, 0)))


def test_non_utc_normalized_to_utc():
    tz = timezone(timedelta(hours=2))
    o = Outage(**_data(detected_at=datetime(2024, 1, 1, 14, 0, tzinfo=tz)))
    assert o.detected_at == datetime(2024, 1, 1, 12, 0, tzinfo=UTC)
    assert o.detected_at.utcoffset() == timedelta(0)


def test_resolved_at_normalized_to_utc():
    tz = timezone(timedelta(hours=-5))
    o = Outage(**_data(resolved_at=datetime(2024, 1, 1, 8, 0, tzinfo=tz)))
    assert o.resolved_at == datetime(2024, 1, 1, 13, 0, tzinfo=UTC)


def test_missing_required_field_rejected():
    d = _data()
    del d["site_name"]
    with pytest.raises(ValidationError):
        Outage(**d)


def test_resolve_request_requires_int():
    assert ResolveOutageRequest(mttr_minutes=5).mttr_minutes == 5
    with pytest.raises(ValidationError):
        ResolveOutageRequest(mttr_minutes="abc")
