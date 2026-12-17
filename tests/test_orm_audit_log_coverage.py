from app.models.orm.audit_log import AuditLogORM


def test_tablename():
    assert AuditLogORM.__tablename__ == "audit_logs"


def test_required_columns_not_nullable():
    cols = AuditLogORM.__table__.c
    assert cols.event_type.nullable is False
    assert cols.entry_hash.nullable is False
    assert cols.created_at.nullable is False


def test_entry_hash_unique_and_chain_columns():
    cols = AuditLogORM.__table__.c
    assert cols.entry_hash.unique is True
    assert cols.prev_hash.nullable is True
    assert cols.prev_hash.type.length == 64
    assert cols.entry_hash.type.length == 64


def test_actor_columns_optional():
    cols = AuditLogORM.__table__.c
    for name in ("email", "actor_id", "correlation_id", "details"):
        assert cols[name].nullable is True


def test_instance_construction():
    row = AuditLogORM(event_type="login", entry_hash="a" * 64)
    assert row.event_type == "login"
    assert row.prev_hash is None
