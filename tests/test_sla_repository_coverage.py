"""Additional unit coverage for app.repositories.sla_repository (issue #1047)."""

from unittest.mock import MagicMock, patch

from app.repositories.sla_repository import DEFAULT_SCAN_DAYS, VALID_BUCKETS, SLARepository


def test_module_constants():
    assert VALID_BUCKETS == ("day", "week", "month")
    assert DEFAULT_SCAN_DAYS == 365


def test_find_by_compute_hash_returns_first_match():
    db = MagicMock()
    sentinel = object()
    db.query.return_value.filter.return_value.first.return_value = sentinel

    assert SLARepository(db).find_by_compute_hash("out_1", "hash") is sentinel


def test_find_by_compute_hash_none_when_missing():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None

    assert SLARepository(db).find_by_compute_hash("out_1", "hash") is None


def test_get_by_outage_none_when_no_rows_at_all():
    db = MagicMock()
    query = db.query.return_value
    query.filter.return_value.first.return_value = None
    query.filter.return_value.order_by.return_value.first.return_value = None

    assert SLARepository(db).get_by_outage("out_1") is None


@patch("app.repositories.sla_repository._orm_to_pydantic", side_effect=lambda value: value)
def test_create_with_existing_hash_is_idempotent(_conv):
    db = MagicMock()
    existing = object()
    repo = SLARepository(db)
    payload = {"outage_id": "out_1", "compute_hash": "h1"}

    with patch.object(repo, "find_by_compute_hash", return_value=existing) as finder:
        result = repo.create(payload)

    assert result is existing
    finder.assert_called_once_with("out_1", "h1")
    db.add.assert_not_called()
    db.commit.assert_not_called()
    db.refresh.assert_called_once_with(existing)


def test_create_if_changed_with_existing_hash_skips_create():
    db = MagicMock()
    existing = object()
    repo = SLARepository(db)
    payload = {"outage_id": "out_1", "compute_hash": "h1"}

    with (
        patch("app.repositories.sla_repository._orm_to_pydantic", side_effect=lambda value: value),
        patch.object(repo, "find_by_compute_hash", return_value=existing),
        patch.object(repo, "create") as create,
    ):
        result = repo.create_if_changed(payload)

    assert result is existing
    create.assert_not_called()
