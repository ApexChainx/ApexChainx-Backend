"""Additional unit coverage for app.repositories.payment_repository (issue #1048)."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.repositories.payment_repository import PaymentRepository


def test_get_returns_none_when_missing():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None

    assert PaymentRepository(db).get("pay_missing") is None


def test_get_by_sla_result_without_lock_skips_for_update():
    db = MagicMock()
    query = db.query.return_value.filter.return_value
    query.first.return_value = None

    assert PaymentRepository(db).get_by_sla_result(1) is None
    query.with_for_update.assert_not_called()


def test_get_by_sla_result_with_lock_uses_for_update():
    db = MagicMock()
    locked = db.query.return_value.filter.return_value.with_for_update.return_value
    locked.first.return_value = None

    assert PaymentRepository(db).get_by_sla_result(1, for_update=True) is None
    db.query.return_value.filter.return_value.with_for_update.assert_called_once()


def test_update_status_missing_returns_none_without_commit():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None

    assert PaymentRepository(db).update_status("pay_missing", "confirmed") is None
    db.commit.assert_not_called()


@patch("app.repositories.payment_repository._orm_to_pydantic", side_effect=lambda value: value)
def test_update_status_persists_status(_conv):
    db = MagicMock()
    orm = SimpleNamespace(status="pending")
    db.query.return_value.filter.return_value.first.return_value = orm

    result = PaymentRepository(db).update_status("pay_1", "confirmed")

    assert result is orm
    assert orm.status == "confirmed"
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(orm)


def test_create_for_sla_result_requires_sla_id():
    repo = PaymentRepository(MagicMock())

    with pytest.raises(ValueError):
        repo.create_for_sla_result("out_1", SimpleNamespace(id=None, amount=10))


def test_create_for_sla_result_returns_existing_without_insert():
    db = MagicMock()
    repo = PaymentRepository(db)
    existing = object()

    with patch.object(repo, "get_by_sla_result", return_value=existing) as lookup:
        result = repo.create_for_sla_result("out_1", SimpleNamespace(id=5, amount=10))

    assert result is existing
    lookup.assert_called_once_with(5, for_update=True)
    db.add.assert_not_called()


@patch("app.repositories.payment_repository._orm_to_pydantic", side_effect=lambda value: value)
def test_list_empty_returns_zero_total_and_unknown_sort_falls_back(_conv):
    db = MagicMock()
    query = db.query.return_value
    query.add_columns.return_value = query
    query.order_by.return_value = query
    query.offset.return_value = query
    query.limit.return_value = query
    query.all.return_value = []

    items, total = PaymentRepository(db).list(sort_by="not_a_column")

    assert items == []
    assert total == 0
