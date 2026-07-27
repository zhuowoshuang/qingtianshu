from __future__ import annotations

from app.db_runtime import DatabaseRuntime, adapt_sql


def test_sqlite_runtime_preserves_mapping_rows(tmp_path) -> None:
    runtime = DatabaseRuntime.sqlite(tmp_path / "app.db")

    with runtime.connect() as connection:
        connection.execute("CREATE TABLE sample (id TEXT PRIMARY KEY, value TEXT)")
        connection.execute(
            "INSERT INTO sample(id, value) VALUES (?, ?)",
            ("1", "ok"),
        )
        row = connection.execute(
            "SELECT * FROM sample WHERE id = ?",
            ("1",),
        ).fetchone()

    assert dict(row) == {"id": "1", "value": "ok"}


def test_postgres_sql_adapter_rewrites_only_placeholders() -> None:
    assert adapt_sql("SELECT '?' AS literal, id FROM t WHERE id = ?") == (
        "SELECT '?' AS literal, id FROM t WHERE id = %s"
    )


def test_postgres_sql_adapter_preserves_escaped_single_quote() -> None:
    assert adapt_sql("SELECT 'it''s ?' AS literal WHERE id = ?") == (
        "SELECT 'it''s ?' AS literal WHERE id = %s"
    )


def test_postgres_sql_adapter_replaces_sqlite_rowid_only_outside_literals() -> None:
    assert adapt_sql(
        "SELECT 'rowid' AS label FROM runs "
        "ORDER BY runs.created_at DESC, runs.rowid DESC"
    ) == (
        "SELECT 'rowid' AS label FROM runs "
        "ORDER BY runs.created_at DESC, runs.ctid DESC"
    )
