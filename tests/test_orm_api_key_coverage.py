from app.models.orm.api_key import ApiKeyORM


def test_tablename():
    assert ApiKeyORM.__tablename__ == "api_keys"


def test_hashed_key_unique_indexed_required():
    col = ApiKeyORM.__table__.c.hashed_key
    assert col.unique is True
    assert col.index is True
    assert col.nullable is False
    assert col.type.length == 64


def test_created_by_required_and_optional_fields():
    cols = ApiKeyORM.__table__.c
    assert cols.created_by.nullable is False
    for name in ("name", "expires_at", "revoked_at"):
        assert cols[name].nullable is True
    assert cols.scopes.nullable is False


def test_primary_key_is_id():
    pk = [c.name for c in ApiKeyORM.__table__.primary_key.columns]
    assert pk == ["id"]


def test_instance_construction():
    k = ApiKeyORM(hashed_key="h" * 64, created_by="admin", scopes=["read"])
    assert k.hashed_key == "h" * 64
    assert k.scopes == ["read"]
    assert k.revoked_at is None
