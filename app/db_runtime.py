from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import date, datetime
from pathlib import Path
import re
import sqlite3
from threading import Lock
from typing import Any, Literal

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


Backend = Literal["sqlite", "postgresql"]


def _adapt_insert_or_ignore(sql: str) -> str:
    if not re.search(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", sql, re.IGNORECASE):
        return sql
    translated = re.sub(
        r"\bINSERT\s+OR\s+IGNORE\s+INTO\b",
        "INSERT INTO",
        sql,
        count=1,
        flags=re.IGNORECASE,
    )
    terminator = ";" if translated.rstrip().endswith(";") else ""
    body = translated.rstrip().removesuffix(";").rstrip()
    return f"{body} ON CONFLICT DO NOTHING{terminator}"


def adapt_sql(sql: str) -> str:
    """Convert qmark parameters to psycopg parameters without touching literals."""
    output: list[str] = []
    index = 0
    in_single_quote = False
    in_double_quote = False
    in_line_comment = False
    in_block_comment = False
    while index < len(sql):
        char = sql[index]
        following = sql[index + 1] if index + 1 < len(sql) else ""
        if in_line_comment:
            output.append(char)
            if char == "\n":
                in_line_comment = False
            index += 1
            continue
        if in_block_comment:
            output.append(char)
            if char == "*" and following == "/":
                output.append(following)
                index += 2
                in_block_comment = False
            else:
                index += 1
            continue
        if in_single_quote:
            output.append(char)
            if char == "'" and following == "'":
                output.append(following)
                index += 2
                continue
            if char == "'":
                in_single_quote = False
            index += 1
            continue
        if in_double_quote:
            output.append(char)
            if char == '"' and following == '"':
                output.append(following)
                index += 2
                continue
            if char == '"':
                in_double_quote = False
            index += 1
            continue
        if char == "-" and following == "-":
            output.extend((char, following))
            index += 2
            in_line_comment = True
            continue
        if char == "/" and following == "*":
            output.extend((char, following))
            index += 2
            in_block_comment = True
            continue
        if char == "'":
            output.append(char)
            in_single_quote = True
        elif char == '"':
            output.append(char)
            in_double_quote = True
        elif (
            sql[index : index + 5].lower() == "rowid"
            and (index == 0 or not (sql[index - 1].isalnum() or sql[index - 1] == "_"))
            and (
                index + 5 == len(sql)
                or not (
                    sql[index + 5].isalnum()
                    or sql[index + 5] == "_"
                )
            )
        ):
            output.append("ctid")
            index += 5
            continue
        elif char == "?":
            output.append("%s")
        else:
            output.append(char)
        index += 1
    return _adapt_insert_or_ignore("".join(output))


class PostgresConnection:
    def __init__(self, connection: Any):
        self._connection = connection

    def execute(self, sql: str, params: Any = None):
        if sql.strip().rstrip(";").upper() == "BEGIN IMMEDIATE":
            return PostgresCursor(self._connection.execute("SELECT 1"))
        return PostgresCursor(self._connection.execute(adapt_sql(sql), params))

    def executemany(self, sql: str, params_seq: Any):
        return PostgresCursor(
            self._connection.executemany(adapt_sql(sql), params_seq)
        )

    def executescript(self, sql: str):
        return self._connection.execute(sql)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connection, name)


def _normalize_postgres_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _normalize_postgres_row(row: Any) -> Any:
    if isinstance(row, dict):
        return {
            key: _normalize_postgres_value(value)
            for key, value in row.items()
        }
    return row


class PostgresCursor:
    def __init__(self, cursor: Any):
        self._cursor = cursor

    def fetchone(self):
        return _normalize_postgres_row(self._cursor.fetchone())

    def fetchall(self):
        return [
            _normalize_postgres_row(row)
            for row in self._cursor.fetchall()
        ]

    def __iter__(self):
        for row in self._cursor:
            yield _normalize_postgres_row(row)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._cursor, name)


class _SQLiteConnectionContext(AbstractContextManager[sqlite3.Connection]):
    def __init__(self, path: Path, *, write: bool):
        self._path = path
        self._write = write
        self._connection: sqlite3.Connection | None = None

    def __enter__(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self._path,
            timeout=30,
            check_same_thread=False,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        if self._write:
            connection.execute("BEGIN IMMEDIATE")
        self._connection = connection
        return connection

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        assert self._connection is not None
        try:
            if exc_type is None:
                self._connection.commit()
            else:
                self._connection.rollback()
        finally:
            self._connection.close()
        return False


class _PostgresConnectionContext(AbstractContextManager[PostgresConnection]):
    def __init__(self, pool: ConnectionPool):
        self._pool_context = pool.connection()
        self._connection: Any = None

    def __enter__(self) -> PostgresConnection:
        self._connection = self._pool_context.__enter__()
        return PostgresConnection(self._connection)

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        return bool(self._pool_context.__exit__(exc_type, exc_value, traceback))


class DatabaseRuntime:
    def __init__(
        self,
        *,
        backend: Backend,
        sqlite_path: Path | None = None,
        database_url: str = "",
        pool_min_size: int = 1,
        pool_max_size: int = 5,
        connect_timeout_seconds: int = 5,
    ):
        if pool_min_size < 1:
            raise ValueError("database pool minimum size must be at least 1")
        if pool_max_size < pool_min_size:
            raise ValueError("database pool maximum size must be >= minimum size")
        self.backend = backend
        self.sqlite_path = sqlite_path
        self.database_url = database_url
        self.pool_min_size = pool_min_size
        self.pool_max_size = pool_max_size
        self.connect_timeout_seconds = connect_timeout_seconds
        self._pool: ConnectionPool | None = None
        self._pool_lock = Lock()

    @classmethod
    def sqlite(cls, path: Path) -> "DatabaseRuntime":
        return cls(backend="sqlite", sqlite_path=Path(path))

    @classmethod
    def postgresql(
        cls,
        database_url: str,
        *,
        pool_min_size: int = 1,
        pool_max_size: int = 5,
        connect_timeout_seconds: int = 5,
    ) -> "DatabaseRuntime":
        normalized_url = database_url.replace(
            "postgresql+psycopg://",
            "postgresql://",
            1,
        )
        return cls(
            backend="postgresql",
            database_url=normalized_url,
            pool_min_size=pool_min_size,
            pool_max_size=pool_max_size,
            connect_timeout_seconds=connect_timeout_seconds,
        )

    @classmethod
    def from_settings(cls, settings: Any) -> "DatabaseRuntime":
        if settings.database_url:
            return cls.postgresql(
                settings.database_url,
                pool_min_size=settings.database_pool_min_size,
                pool_max_size=settings.database_pool_max_size,
                connect_timeout_seconds=settings.database_connect_timeout_seconds,
            )
        return cls.sqlite(settings.database_path)

    def _postgres_pool(self) -> ConnectionPool:
        if self._pool is not None:
            return self._pool
        with self._pool_lock:
            if self._pool is None:
                pool = ConnectionPool(
                    self.database_url,
                    min_size=self.pool_min_size,
                    max_size=self.pool_max_size,
                    kwargs={
                        "row_factory": dict_row,
                        "connect_timeout": self.connect_timeout_seconds,
                    },
                    open=False,
                )
                pool.open(wait=True)
                self._pool = pool
        return self._pool

    def connect(self, *, write: bool = False):
        if self.backend == "sqlite":
            if self.sqlite_path is None:
                raise RuntimeError("SQLite path is not configured")
            return _SQLiteConnectionContext(self.sqlite_path, write=write)
        return _PostgresConnectionContext(self._postgres_pool())

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
