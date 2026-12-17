"""Additional unit coverage for app.repositories.outage_repository (issue #1046)."""

from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

from app.models.enums import OutageStatus, Severity
from app.models.outage_dto import OutageSortDirection, OutageSortField
from app.repositories.outage_repository import (
    ALLOWED_STATUS_TRANSITIONS,
    OutageRepository,
    _as_utc,
    _enum_value,
)


def _query():
    query = MagicMock()
    query.filter.return_value = query
    query.order_by.return_value = query
    query.add_columns.return_value = query
    query.offset.return_value = query
    query.limit.return_value = query
    return query


def test_as_utc_naive_gets_utc():
    assert _as_utc(datetime(2024, 1, 1)).tzinfo == UTC


def test_as_utc_none_and_aware_unchanged():
    aware = datetime(2024, 1, 1, tzinfo=UTC)
    assert _as_utc(None) is None
    assert _as_utc(aware) is aware


def test_enum_value_handles_enum_and_plain():
    assert _enum_value(Severity.critical) == Severity.critical.value
    assert _enum_value("raw") == "raw"


def test_resolved_is_terminal_status():
    assert ALLOWED_STATUS_TRANSITIONS[OutageStatus.resolved.value] == {OutageStatus.resolved.value}


@patch("app.repositories.outage_repository._orm_to_pydantic", side_effect=lambda value: value)
def test_list_without_total_returns_none_total(_conv):
    db = MagicMock()
    query = _query()
    db.query.return_value = query
    query.all.return_value = ["a", "b"]

    result = OutageRepository(db).list(include_total=False, page=2, page_size=2)

    assert result["total"] is None
    assert result["items"] == ["a", "b"]
    query.offset.assert_called_with(2)
    query.limit.assert_called_with(2)


@patch("app.repositories.outage_repository._orm_to_pydantic", side_effect=lambda value: value)
def test_list_empty_page_reports_zero_total_and_sort_echo(_conv):
    db = MagicMock()
    query = _query()
    db.query.return_value = query
    query.all.return_value = []

    result = OutageRepository(db).list(
        sort_by=OutageSortField.site_name, sort_direction=OutageSortDirection.asc
    )

    assert result["items"] == []
    assert result["total"] == 0
    assert result["sort_by"] == "site_name"
    assert result["sort_direction"] == "asc"
    assert result["page"] == 1
    assert result["page_size"] == 20


@patch("app.repositories.outage_repository._orm_to_pydantic", side_effect=lambda value: value)
def test_list_applies_one_filter_per_argument(_conv):
    db = MagicMock()
    query = _query()
    db.query.return_value = query
    query.all.return_value = []

    OutageRepository(db).list(
        severity=Severity.critical,
        status=OutageStatus.open,
        search="abc",
        start_date=datetime(2024, 1, 1, tzinfo=UTC),
        end_date=datetime(2024, 2, 1, tzinfo=UTC),
    )

    assert query.filter.call_count == 5


@patch("app.repositories.outage_repository._orm_to_pydantic", side_effect=lambda value: value)
def test_list_without_filters_does_not_filter(_conv):
    db = MagicMock()
    query = _query()
    db.query.return_value = query
    query.all.return_value = []

    OutageRepository(db).list()

    query.filter.assert_not_called()
