import pytest

from app.db import session as session_module


class _FakeSession:
    def __init__(self):
        self.closed = 0

    def close(self):
        self.closed += 1


def test_connect_args_postgres_sets_planner_options():
    args = session_module._connect_args("postgresql://u:p@h/db")
    assert args == {"options": session_module.SEARCH_PLANNER_OPTIONS}


def test_connect_args_other_backend_empty():
    assert session_module._connect_args("sqlite:///x.db") == {}


@pytest.mark.parametrize("dep,factory", [("get_db", "SessionLocal"), ("get_audit_db", "AuditSessionLocal")])
def test_dependency_yields_and_closes(monkeypatch, dep, factory):
    fake = _FakeSession()
    monkeypatch.setattr(session_module, factory, lambda: fake)
    gen = getattr(session_module, dep)()
    assert next(gen) is fake
    assert fake.closed == 0
    with pytest.raises(StopIteration):
        next(gen)
    assert fake.closed == 1


@pytest.mark.parametrize("dep,factory", [("get_db", "SessionLocal"), ("get_audit_db", "AuditSessionLocal")])
def test_dependency_closes_on_exception(monkeypatch, dep, factory):
    fake = _FakeSession()
    monkeypatch.setattr(session_module, factory, lambda: fake)
    gen = getattr(session_module, dep)()
    next(gen)
    with pytest.raises(RuntimeError):
        gen.throw(RuntimeError("boom"))
    assert fake.closed == 1
