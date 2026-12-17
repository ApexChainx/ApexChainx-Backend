"""Regression tests for deterministic SLA metrics aggregation snapshots."""

import pytest

from app.sla_operations.services.sla_metrics_aggregation import (
    SLAMetricsAggregation,
    SLAMetricsAggregationService,
    aggregate_sla_metrics,
)

FIELDS = {"total_outages", "violation_rate", "avg_mttr", "payout_sum"}


def test_empty_iterable_returns_a_zeroed_snapshot():
    snapshot = aggregate_sla_metrics([])

    assert snapshot.to_dict() == {
        "total_outages": 0,
        "violation_rate": 0.0,
        "avg_mttr": 0.0,
        "payout_sum": 0.0,
    }
    assert snapshot.model_dump() == snapshot.to_dict()
    assert set(snapshot.model_dump()) == FIELDS
    assert snapshot["total_outages"] == 0


def test_snapshot_round_trips_through_a_dict():
    records = [
        {"status": "violated", "mttr_minutes": 10, "amount": 100},
        {"status": "met", "mttr_minutes": 20, "amount": 50},
        {"status": "BREACHED", "mttr_minutes": 30, "amount": 25},
    ]

    snapshot = aggregate_sla_metrics(records)
    payload = snapshot.model_dump()

    assert payload == {
        "total_outages": 3,
        "violation_rate": 0.6667,
        "avg_mttr": 20.0,
        "payout_sum": 175.0,
    }
    assert SLAMetricsAggregation(**payload) == snapshot
    assert set(payload) == FIELDS


def test_generator_input_and_alias_service_agree():
    records = [
        {"status": "met", "mttr_minutes": 5, "amount": 10},
        {"status": "violation", "mttr_minutes": 15, "amount": 20},
    ]

    expected = aggregate_sla_metrics(records)
    actual = SLAMetricsAggregationService().aggregate_metrics(r for r in records)

    assert actual == expected
    assert actual.violation_rate == 0.5


@pytest.mark.parametrize(
    ("records", "message"),
    [
        (None, "records must be an iterable, not None"),
        ("not-a-list", "records must be an iterable of SLA records"),
        ({"status": "met"}, "records must be an iterable of SLA records"),
        ([{"status": "met", "mttr_minutes": -1, "amount": 1}], "negative mttr_minutes"),
        ([{"status": "  ", "mttr_minutes": 1, "amount": 1}], "invalid status"),
        ([{"status": "met", "amount": 1}], "missing required field 'mttr_minutes'"),
        ([{"status": "met", "mttr_minutes": True, "amount": 1}], "invalid mttr_minutes"),
        ([{"status": "met", "mttr_minutes": float("nan"), "amount": 1}], "non-finite mttr_minutes"),
    ],
)
def test_invalid_records_fail_fast(records, message):
    with pytest.raises((TypeError, ValueError), match=message):
        aggregate_sla_metrics(records)
