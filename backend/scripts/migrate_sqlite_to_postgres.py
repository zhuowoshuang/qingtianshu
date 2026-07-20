"""One-time, auditable SQLite to PostgreSQL data transfer.

The PostgreSQL schema must already be at the current Alembic head. The script
never changes schema and requires an explicit replacement flag before clearing
business tables in the dedicated target database.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, MetaData, create_engine, func, inspect, select, text
from sqlalchemy.engine import Connection, Engine


SENSITIVE_TABLES = frozenset({"api_configs", "user_api_configs"})


def _coerce(value: Any, column) -> Any:
    if value is None:
        return None
    if isinstance(column.type, JSON) and isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    if isinstance(column.type, DateTime) and isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
    if isinstance(column.type, Date) and not isinstance(column.type, DateTime) and isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return value
    if isinstance(column.type, Boolean) and not isinstance(value, bool):
        return str(value).strip().lower() in {"1", "true", "yes", "on"}
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _check_source(source: Engine) -> None:
    with source.connect() as connection:
        result = connection.execute(text("PRAGMA integrity_check")).scalar_one()
        if result != "ok":
            raise RuntimeError(f"SQLite integrity_check failed: {result}")


def _truncate_target(connection: Connection, target_meta: MetaData) -> None:
    tables = [table for table in target_meta.sorted_tables if table.name != "alembic_version"]
    if not tables:
        return
    if connection.dialect.name == "postgresql":
        quoted = ", ".join(connection.dialect.identifier_preparer.format_table(table) for table in tables)
        connection.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))
    else:
        for table in reversed(tables):
            connection.execute(table.delete())


def _is_integer_primary_key(column) -> bool:
    try:
        return column.type.python_type is int
    except (AttributeError, NotImplementedError):
        return False


def _sanitize_imported_row(table_name: str, row: dict[str, Any]) -> dict[str, Any]:
    """Keep ownership keys while preventing legacy accounts from authenticating."""
    if table_name == "users":
        if "is_active" in row:
            row["is_active"] = False
        if "status" in row:
            row["status"] = "disabled"
    return row


def transfer(
    source: Engine,
    target: Engine,
    *,
    replace_target: bool,
    batch_size: int = 2000,
    include_sensitive_tables: bool = False,
    activate_imported_users: bool = False,
) -> dict[str, Any]:
    if target.dialect.name not in {"postgresql", "sqlite"}:
        raise RuntimeError("target must be PostgreSQL")
    _check_source(source)
    source_meta, target_meta = MetaData(), MetaData()
    source_meta.reflect(bind=source)
    target_meta.reflect(bind=target)
    if "alembic_version" not in target_meta.tables:
        raise RuntimeError("target schema is not migrated: alembic_version missing")

    copied: dict[str, int] = {}
    source_counts: dict[str, int] = {}
    verification: dict[str, dict[str, int | bool]] = {}
    skipped_sensitive_tables: list[str] = []
    with source.connect().execution_options(stream_results=True) as source_connection, target.begin() as target_connection:
        business_tables = [table for table in target_meta.sorted_tables if table.name != "alembic_version"]
        existing = sum(int(target_connection.execute(select(func.count()).select_from(table)).scalar_one()) for table in business_tables)
        if existing and not replace_target:
            raise RuntimeError(f"target contains {existing} business rows; pass --replace-target for a dedicated new database")
        if replace_target:
            _truncate_target(target_connection, target_meta)
        if target_connection.dialect.name == "postgresql":
            target_connection.execute(text("SET LOCAL session_replication_role = replica"))

        for target_table in business_tables:
            source_table = source_meta.tables.get(target_table.name)
            source_counts[target_table.name] = (
                int(source_connection.execute(select(func.count()).select_from(source_table)).scalar_one())
                if source_table is not None
                else 0
            )
            if target_table.name in SENSITIVE_TABLES and not include_sensitive_tables:
                copied[target_table.name] = 0
                skipped_sensitive_tables.append(target_table.name)
                continue
            if source_table is None:
                copied[target_table.name] = 0
                continue
            common = [column.name for column in target_table.columns if column.name in source_table.c]
            if not common:
                copied[target_table.name] = 0
                continue
            result = source_connection.execute(select(*(source_table.c[name] for name in common)))
            count = 0
            while True:
                rows = result.mappings().fetchmany(batch_size)
                if not rows:
                    break
                payload = []
                for row in rows:
                    item = {name: _coerce(row[name], target_table.c[name]) for name in common}
                    if not activate_imported_users:
                        item = _sanitize_imported_row(target_table.name, item)
                    payload.append(item)
                target_connection.execute(target_table.insert(), payload)
                count += len(payload)
            copied[target_table.name] = count

        if target_connection.dialect.name == "postgresql":
            target_connection.execute(text("SET LOCAL session_replication_role = origin"))
            for table in business_tables:
                integer_pk = next((column for column in table.primary_key.columns if _is_integer_primary_key(column)), None)
                if integer_pk is None:
                    continue
                sequence = target_connection.execute(
                    text("SELECT pg_get_serial_sequence(:table_name, :column_name)"),
                    {"table_name": table.name, "column_name": integer_pk.name},
                ).scalar_one_or_none()
                if sequence:
                    target_connection.execute(
                        text("SELECT setval(:sequence, COALESCE((SELECT MAX(" + target_connection.dialect.identifier_preparer.quote(integer_pk.name) + ") FROM " + target_connection.dialect.identifier_preparer.format_table(table) + "), 1), true)"),
                        {"sequence": sequence},
                    )
        for table in business_tables:
            target_rows = int(target_connection.execute(select(func.count()).select_from(table)).scalar_one())
            copied_rows = copied.get(table.name, 0)
            verification[table.name] = {
                "source_rows": source_counts.get(table.name, 0),
                "copied_rows": copied_rows,
                "target_rows": target_rows,
                "matched": target_rows == copied_rows,
            }
        mismatched = [name for name, item in verification.items() if not item["matched"]]
        if mismatched:
            raise RuntimeError(f"migration row-count verification failed: {', '.join(sorted(mismatched))}")
    return {
        "copied": copied,
        "verification": verification,
        "total_rows": sum(copied.values()),
        "skipped_sensitive_tables": sorted(skipped_sensitive_tables),
        "imported_users_activated": activate_imported_users,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--target", required=True)
    parser.add_argument("--replace-target", action="store_true")
    parser.add_argument("--batch-size", type=int, default=2000)
    parser.add_argument("--include-sensitive-tables", action="store_true")
    parser.add_argument("--activate-imported-users", action="store_true")
    parser.add_argument("--evidence", type=Path, default=Path("/evidence/sqlite-postgres-migration.json"))
    args = parser.parse_args()
    source_path = args.source.resolve()
    if not source_path.is_file():
        raise FileNotFoundError(source_path)
    source = create_engine(f"sqlite:///{source_path.as_posix()}")
    target = create_engine(args.target, pool_pre_ping=True)
    result = transfer(
        source,
        target,
        replace_target=args.replace_target,
        batch_size=max(100, args.batch_size),
        include_sensitive_tables=args.include_sensitive_tables,
        activate_imported_users=args.activate_imported_users,
    )
    evidence = {"source": str(source_path), "source_sha256": _sha256(source_path), "target_dialect": target.dialect.name, **result, "completed_at": datetime.now().astimezone().isoformat()}
    args.evidence.parent.mkdir(parents=True, exist_ok=True)
    args.evidence.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(evidence, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
