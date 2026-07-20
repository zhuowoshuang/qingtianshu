from sqlalchemy import Column, Integer, JSON, MetaData, String, Table, create_engine, select

from scripts.migrate_sqlite_to_postgres import transfer


def _schema(engine):
    metadata = MetaData()
    Table("alembic_version", metadata, Column("version_num", String(32), primary_key=True))
    Table("sample_rows", metadata, Column("id", Integer, primary_key=True), Column("payload", JSON), Column("name", String(40)))
    Table(
        "users",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("username", String(50)),
        Column("password_hash", String(200)),
        Column("status", String(20)),
        Column("is_active", Integer),
    )
    Table("api_configs", metadata, Column("id", Integer, primary_key=True), Column("api_key", String(200)))
    Table("user_api_configs", metadata, Column("id", Integer, primary_key=True), Column("api_key", String(200)))
    metadata.create_all(engine)
    return metadata


def test_transfer_replaces_target_and_preserves_structured_values(tmp_path):
    source = create_engine(f"sqlite:///{tmp_path / 'source.db'}")
    target = create_engine(f"sqlite:///{tmp_path / 'target.db'}")
    source_meta, target_meta = _schema(source), _schema(target)
    with source.begin() as connection:
        connection.execute(source_meta.tables["alembic_version"].insert(), {"version_num": "head"})
        connection.execute(source_meta.tables["sample_rows"].insert(), [{"id": 7, "payload": {"ready": True}, "name": "真实样本"}])
    with target.begin() as connection:
        connection.execute(target_meta.tables["alembic_version"].insert(), {"version_num": "head"})
        connection.execute(target_meta.tables["sample_rows"].insert(), {"id": 1, "payload": {}, "name": "旧值"})

    result = transfer(source, target, replace_target=True, batch_size=100)

    assert result["copied"]["sample_rows"] == 1
    assert result["verification"]["sample_rows"] == {
        "source_rows": 1,
        "copied_rows": 1,
        "target_rows": 1,
        "matched": True,
    }
    with target.connect() as connection:
        row = connection.execute(select(target_meta.tables["sample_rows"])).mappings().one()
    assert row["id"] == 7
    assert row["payload"] == {"ready": True}
    assert row["name"] == "真实样本"


def test_transfer_refuses_nonempty_target_without_explicit_replace(tmp_path):
    source = create_engine(f"sqlite:///{tmp_path / 'source.db'}")
    target = create_engine(f"sqlite:///{tmp_path / 'target.db'}")
    source_meta, target_meta = _schema(source), _schema(target)
    with source.begin() as connection:
        connection.execute(source_meta.tables["alembic_version"].insert(), {"version_num": "head"})
    with target.begin() as connection:
        connection.execute(target_meta.tables["alembic_version"].insert(), {"version_num": "head"})
        connection.execute(target_meta.tables["sample_rows"].insert(), {"id": 1, "payload": {}, "name": "保留"})

    try:
        transfer(source, target, replace_target=False, batch_size=100)
    except RuntimeError as exc:
        assert "target contains" in str(exc)
    else:
        raise AssertionError("non-empty target must require explicit replacement")


def test_transfer_disables_accounts_and_skips_sensitive_credentials(tmp_path):
    source = create_engine(f"sqlite:///{tmp_path / 'source.db'}")
    target = create_engine(f"sqlite:///{tmp_path / 'target.db'}")
    source_meta, target_meta = _schema(source), _schema(target)
    with source.begin() as connection:
        connection.execute(source_meta.tables["alembic_version"].insert(), {"version_num": "head"})
        connection.execute(
            source_meta.tables["users"].insert(),
            {"id": 9, "username": "legacy", "password_hash": "legacy-hash", "status": "active", "is_active": 1},
        )
        connection.execute(source_meta.tables["api_configs"].insert(), {"id": 1, "api_key": "must-not-copy"})
        connection.execute(source_meta.tables["user_api_configs"].insert(), {"id": 1, "api_key": "must-not-copy"})
    with target.begin() as connection:
        connection.execute(target_meta.tables["alembic_version"].insert(), {"version_num": "head"})

    result = transfer(source, target, replace_target=True, batch_size=100)

    assert result["skipped_sensitive_tables"] == ["api_configs", "user_api_configs"]
    assert result["verification"]["api_configs"]["matched"] is True
    assert result["verification"]["user_api_configs"]["matched"] is True
    assert result["imported_users_activated"] is False
    with target.connect() as connection:
        user = connection.execute(select(target_meta.tables["users"])).mappings().one()
        assert user["status"] == "disabled"
        assert user["is_active"] == 0
        assert connection.execute(select(target_meta.tables["api_configs"])).first() is None
