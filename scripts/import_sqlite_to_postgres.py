from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

import psycopg
from psycopg import sql
from psycopg.rows import dict_row


EXCLUDED_TABLES = {"schema_migrations"}


@dataclass(frozen=True)
class ImportAudit:
    source_sha256: str
    source_counts: dict[str, int]
    target_counts: dict[str, int]
    inserted_counts: dict[str, int]
    mismatches: list[str]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def source_tables(connection: sqlite3.Connection) -> list[str]:
    rows = connection.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
          AND name NOT LIKE 'sqlite_%'
        ORDER BY rowid
        """
    ).fetchall()
    return [
        str(row[0])
        for row in rows
        if str(row[0]) not in EXCLUDED_TABLES
    ]


def source_columns(connection: sqlite3.Connection, table: str) -> list[str]:
    return [
        str(row[1])
        for row in connection.execute(
            f'PRAGMA table_info("{table}")'
        ).fetchall()
    ]


def target_columns(connection: Any, table: str) -> set[str]:
    rows = connection.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = %s
        ORDER BY ordinal_position
        """,
        (table,),
    ).fetchall()
    return {str(row["column_name"]) for row in rows}


def chunks(rows: list[tuple[Any, ...]], size: int):
    for offset in range(0, len(rows), size):
        yield rows[offset : offset + size]


def import_database(
    source_path: Path,
    target_url: str,
    *,
    batch_size: int = 500,
) -> ImportAudit:
    source_path = Path(source_path).resolve()
    if not source_path.is_file():
        raise FileNotFoundError(source_path)
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")

    source = sqlite3.connect(source_path)
    target = psycopg.connect(
        target_url.replace("postgresql+psycopg://", "postgresql://", 1),
        row_factory=dict_row,
        connect_timeout=5,
        autocommit=True,
    )
    source_counts: dict[str, int] = {}
    target_counts: dict[str, int] = {}
    inserted_counts: dict[str, int] = {}
    mismatches: list[str] = []
    try:
        source.execute("BEGIN")
        for table in source_tables(source):
            available_target_columns = target_columns(target, table)
            if not available_target_columns:
                mismatches.append(f"{table}:missing_target_table")
                continue
            columns = [
                column
                for column in source_columns(source, table)
                if column in available_target_columns
            ]
            if not columns:
                mismatches.append(f"{table}:no_shared_columns")
                continue
            quoted_source_columns = ", ".join(
                f'"{column}"' for column in columns
            )
            rows = source.execute(
                f'SELECT {quoted_source_columns} FROM "{table}"'
            ).fetchall()
            source_counts[table] = len(rows)
            statement = sql.SQL(
                "INSERT INTO {} ({}) VALUES ({}) ON CONFLICT DO NOTHING"
            ).format(
                sql.Identifier(table),
                sql.SQL(", ").join(map(sql.Identifier, columns)),
                sql.SQL(", ").join(sql.Placeholder() for _ in columns),
            )
            count_statement = sql.SQL(
                "SELECT COUNT(*) AS count FROM {}"
            ).format(sql.Identifier(table))
            before_row = target.execute(count_statement).fetchone()
            before_count = int(before_row["count"])
            with target.transaction():
                for batch in chunks(rows, batch_size):
                    cursor = target.cursor()
                    cursor.executemany(statement, batch)
            count_row = target.execute(count_statement).fetchone()
            target_counts[table] = int(count_row["count"])
            inserted_counts[table] = target_counts[table] - before_count
            if target_counts[table] < source_counts[table]:
                mismatches.append(
                    f"{table}:source={source_counts[table]}:"
                    f"target={target_counts[table]}"
                )
    finally:
        source.close()
        target.close()

    return ImportAudit(
        source_sha256=file_sha256(source_path),
        source_counts=source_counts,
        target_counts=target_counts,
        inserted_counts=inserted_counts,
        mismatches=mismatches,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--target-url", required=True)
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--audit-output", type=Path)
    args = parser.parse_args()
    audit = import_database(
        args.source,
        args.target_url,
        batch_size=args.batch_size,
    )
    payload = json.dumps(asdict(audit), ensure_ascii=False, indent=2)
    print(payload)
    if args.audit_output:
        args.audit_output.write_text(payload + "\n", encoding="utf-8")
    if audit.mismatches:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
