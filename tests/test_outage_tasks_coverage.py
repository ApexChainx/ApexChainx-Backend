from types import SimpleNamespace

import pytest

from app.tasks import outage_tasks


class _FakeDb:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def _patch(monkeypatch, repo_cls, db, counter):
    monkeypatch.setattr(outage_tasks, "SessionLocal", lambda: db)
    monkeypatch.setattr(outage_tasks, "OutageEventRepository", repo_cls)
    monkeypatch.setattr(outage_tasks, "increment_counter", counter)
    monkeypatch.setattr(
        outage_tasks, "settings", SimpleNamespace(OUTAGE_EVENT_RETENTION_DAYS=30)
    )


def test_task_registered_with_expected_name():
    assert (
        outage_tasks.cleanup_old_outage_events.name
        == "app.tasks.outage_tasks.cleanup_old_outage_events"
    )


def test_cleanup_success_returns_deleted_and_closes_db(monkeypatch):
    db = _FakeDb()
    calls = []

    class Repo:
        def __init__(self, session):
            assert session is db

        def delete_events_older_than(self, cutoff):
            calls.append(cutoff)
            return 7

    counters = []
    _patch(
        monkeypatch,
        Repo,
        db,
        lambda name, value=1: counters.append((name, value)),
    )
    result = outage_tasks.cleanup_old_outage_events()
    assert result["deleted"] == 7
    assert result["cutoff"] == calls[0].isoformat()
    assert counters == [("outage_events_cleanup_deleted", 7)]
    assert db.closed is True


def test_cleanup_zero_deleted(monkeypatch):
    db = _FakeDb()

    class Repo:
        def __init__(self, session):
            pass

        def delete_events_older_than(self, cutoff):
            return 0

    _patch(monkeypatch, Repo, db, lambda name, value=1: None)
    assert outage_tasks.cleanup_old_outage_events()["deleted"] == 0
    assert db.closed is True


def test_cleanup_failure_propagates_and_closes_db(monkeypatch):
    db = _FakeDb()
    counters = []

    class Repo:
        def __init__(self, session):
            pass

        def delete_events_older_than(self, cutoff):
            raise RuntimeError("db down")

    _patch(monkeypatch, Repo, db, lambda name, value=1: counters.append(name))
    with pytest.raises(RuntimeError, match="db down"):
        outage_tasks.cleanup_old_outage_events()
    assert db.closed is True
    assert counters == []
