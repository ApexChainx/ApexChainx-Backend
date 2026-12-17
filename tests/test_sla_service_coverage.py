"""Additional coverage for SLAOrchestrator pure computation helpers."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import ApexValidationError
from app.services.sla_service import SLAOrchestrator, _ensure_aware


def _outage(detected_at, resolved_at):
    return SimpleNamespace(detected_at=detected_at, resolved_at=resolved_at)


@pytest.fixture
def orch():
    return SLAOrchestrator(MagicMock())


def test_ensure_aware_none_and_naive():
    assert _ensure_aware(None) is None
    assert _ensure_aware(datetime(2025, 1, 1)).tzinfo is UTC


def test_parse_period_monthly(orch):
    start, end = orch.parse_period("2025-03")
    assert start == datetime(2025, 3, 1, tzinfo=UTC)
    assert end == datetime(2025, 4, 1, tzinfo=UTC)


def test_parse_period_december_rolls_year(orch):
    _, end = orch.parse_period("2025-12")
    assert end == datetime(2026, 1, 1, tzinfo=UTC)


def test_parse_period_quarterly(orch):
    start, end = orch.parse_period("2025-Q2")
    assert start == datetime(2025, 4, 1, tzinfo=UTC)
    assert end == datetime(2025, 7, 1, tzinfo=UTC)
    start, end = orch.parse_period("2025-Q4")
    assert start == datetime(2025, 10, 1, tzinfo=UTC)
    assert end == datetime(2026, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize("bad", ["", "2025", "2025-13", "2025-00", "2025-Q5", "bogus"])
def test_parse_period_invalid(orch, bad):
    with pytest.raises(ApexValidationError):
        orch.parse_period(bad)


def test_calculate_mttr_empty_is_zero(orch):
    assert orch.calculate_mttr([]) == 0.0


def test_calculate_mttr_average_of_resolved(orch):
    base = datetime(2025, 1, 1, tzinfo=UTC)
    outages = [
        _outage(base, base + timedelta(minutes=10)),
        _outage(base, base + timedelta(minutes=30)),
    ]
    assert orch.calculate_mttr(outages) == 20.0


def test_calculate_mttr_handles_naive_datetimes(orch):
    base = datetime(2025, 1, 1)
    assert orch.calculate_mttr([_outage(base, base + timedelta(minutes=5))]) == 5.0


def test_calculate_mttr_skips_outage_without_detection(orch):
    assert orch.calculate_mttr([_outage(None, None)]) == 0.0


def test_calculate_mttr_unresolved_uses_now(orch):
    started = datetime.now(UTC) - timedelta(minutes=30)
    value = orch.calculate_mttr([_outage(started, None)])
    assert 29.0 <= value <= 32.0


def test_calculate_availability_no_outages(orch):
    assert orch.calculate_availability([], 30) == 100.0


def test_calculate_availability_with_downtime(orch):
    base = datetime(2025, 1, 1, tzinfo=UTC)
    outages = [_outage(base, base + timedelta(hours=1))]
    # 1 day = 1440 minutes, 60 down -> 95.83
    assert orch.calculate_availability(outages, 1) == 95.83


def test_calculate_availability_floors_at_zero(orch):
    base = datetime(2025, 1, 1, tzinfo=UTC)
    outages = [_outage(base, base + timedelta(days=5))]
    assert orch.calculate_availability(outages, 1) == 0.0


def test_check_sla_violations_defaults_and_boundaries(orch):
    assert orch.check_sla_violations(99.9, 60.0, {}) is False
    assert orch.check_sla_violations(99.89, 10.0, {}) is True
    assert orch.check_sla_violations(100.0, 60.1, {}) is True


def test_check_sla_violations_custom_thresholds(orch):
    thresholds = {"availability": 95.0, "mttr": 10.0}
    assert orch.check_sla_violations(96.0, 5.0, thresholds) is False
    assert orch.check_sla_violations(94.0, 5.0, thresholds) is True
    assert orch.check_sla_violations(96.0, 11.0, thresholds) is True
