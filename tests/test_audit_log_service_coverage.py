from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.services import audit_log as mod
from app.services.audit_log import AuditLogService

TS = datetime(2024, 1, 1, tzinfo=UTC)


@contextmanager
def _noop_lock(db, name):
    yield


def _patched():
    return (
        patch.object(mod, "blocking_advisory_lock", _noop_lock),
        patch.object(mod, "AuditLogORM", MagicMock()),
        patch.object(mod, "desc", MagicMock()),
        patch.object(mod, "scrub_details", lambda d: d),
    )


def _db(last):
    db = MagicMock()
    db.query.return_value.order_by.return_value.first.return_value = last
    return db


def _run_log_event(last, **kwargs):
    svc = AuditLogService(db_session_factory=MagicMock())
    db = _db(last)
    p1, p2, p3, p4 = _patched()
    with p1, p2 as orm, p3, p4:
        svc.log_event(db, "evt", **kwargs)
    return svc, db, orm


def test_compute_entry_hash_deterministic_hex():
    a = AuditLogService._compute_entry_hash(None, "e", {"k": 1}, "c", TS)
    b = AuditLogService._compute_entry_hash(None, "e", {"k": 1}, "c", TS)
    assert a == b
    assert len(a) == 64
    int(a, 16)


def test_compute_entry_hash_changes_with_inputs():
    base = AuditLogService._compute_entry_hash(None, "e", None, "c", TS)
    assert base != AuditLogService._compute_entry_hash("x", "e", None, "c", TS)
    assert base != AuditLogService._compute_entry_hash(None, "f", None, "c", TS)
    assert base != AuditLogService._compute_entry_hash(None, "e", {"a": 1}, "c", TS)
    assert base != AuditLogService._compute_entry_hash(None, "e", None, "d", TS)


def test_log_event_first_entry_has_no_prev_hash():
    svc, db, orm = _run_log_event(None, correlation_id="cid-1", email="a@b.c")
    kwargs = orm.call_args.kwargs
    assert kwargs["prev_hash"] is None
    assert kwargs["correlation_id"] == "cid-1"
    assert kwargs["email"] == "a@b.c"
    assert kwargs["event_type"] == "evt"
    db.add.assert_called_once()
    db.commit.assert_called_once()
    assert svc._last_hash == kwargs["entry_hash"]


def test_log_event_chains_to_previous_entry():
    last = SimpleNamespace(entry_hash="prevhash")
    _, _, orm = _run_log_event(last, correlation_id="c")
    assert orm.call_args.kwargs["prev_hash"] == "prevhash"


def test_log_event_uses_context_correlation_id_when_missing():
    p = patch.object(mod, "get_correlation_id", lambda: "ctx-id")
    with p:
        _, _, orm = _run_log_event(None)
    assert orm.call_args.kwargs["correlation_id"] == "ctx-id"


def test_log_uses_session_factory_and_records_event():
    db = MagicMock()

    @contextmanager
    def factory():
        yield db

    svc = AuditLogService(db_session_factory=factory)
    with patch.object(svc, "log_event") as le, patch.object(mod.settings, "DATABASE_AUDIT_URL", None):
        svc.log("evt", {"a": 1})
    le.assert_called_once_with(db, "evt", details={"a": 1})


def _entry(id_, prev, event="e"):
    h = AuditLogService._compute_entry_hash(prev, event, None, "c", TS)
    return SimpleNamespace(
        id=id_, event_type=event, details=None, correlation_id="c", created_at=TS, prev_hash=prev, entry_hash=h
    )


def _svc_with_entries(entries):
    db = MagicMock()
    db.query.return_value.order_by.return_value.all.return_value = entries

    @contextmanager
    def factory():
        yield db

    return AuditLogService(db_session_factory=factory)


def test_verify_chain_empty():
    svc = _svc_with_entries([])
    with patch.object(mod.settings, "DATABASE_AUDIT_URL", None):
        res = svc.verify_chain()
    assert res == {"verified": True, "first_bad_id": None, "total_entries": 0, "last_hash": None}


def test_verify_chain_valid_and_tampered():
    e1 = _entry(1, None)
    e2 = _entry(2, e1.entry_hash)
    with patch.object(mod.settings, "DATABASE_AUDIT_URL", None):
        ok = _svc_with_entries([e1, e2]).verify_chain()
        assert ok["verified"] is True
        assert ok["total_entries"] == 2
        assert ok["last_hash"] == e2.entry_hash

        e2.event_type = "tampered"
        bad = _svc_with_entries([e1, e2]).verify_chain()
    assert bad["verified"] is False
    assert bad["first_bad_id"] == 2
