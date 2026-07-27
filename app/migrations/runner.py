from __future__ import annotations

import argparse
from pathlib import Path
from urllib.parse import urlparse

import psycopg
from psycopg.rows import dict_row


POSTGRES_MIGRATIONS_DIR = Path(__file__).resolve().parent / "postgresql"


class MigrationRunner:
    def __init__(self, database_url: str):
        self.database_url = database_url.replace(
            "postgresql+psycopg://",
            "postgresql://",
            1,
        )
        paths = sorted(POSTGRES_MIGRATIONS_DIR.glob("*.sql"))
        if not paths:
            raise RuntimeError("no PostgreSQL migrations found")
        self.paths = paths
        self.expected_head = paths[-1].stem

    def _connect(self):
        return psycopg.connect(
            self.database_url,
            row_factory=dict_row,
            connect_timeout=5,
        )

    def apply_all(self) -> list[str]:
        applied_now: list[str] = []
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    migration_id TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            applied = {
                str(row["migration_id"])
                for row in connection.execute(
                    "SELECT migration_id FROM schema_migrations"
                ).fetchall()
            }
            for path in self.paths:
                migration_id = path.stem
                if migration_id in applied:
                    continue
                with connection.transaction():
                    connection.execute(path.read_text(encoding="utf-8"))
                    connection.execute(
                        """
                        INSERT INTO schema_migrations(migration_id)
                        VALUES (%s)
                        """,
                        (migration_id,),
                    )
                applied_now.append(migration_id)
        return applied_now

    def current_head(self) -> str | None:
        with self._connect() as connection:
            exists = connection.execute(
                """
                SELECT to_regclass('public.schema_migrations') AS table_name
                """
            ).fetchone()
            if not exists or exists["table_name"] is None:
                return None
            row = connection.execute(
                """
                SELECT migration_id
                FROM schema_migrations
                ORDER BY applied_at DESC, migration_id DESC
                LIMIT 1
                """
            ).fetchone()
            return str(row["migration_id"]) if row else None

    def list_public_tables(self) -> set[str]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT tablename
                FROM pg_tables
                WHERE schemaname = 'public'
                """
            ).fetchall()
        return {str(row["tablename"]) for row in rows}

    def reset_public_schema_for_test(self) -> None:
        parsed = urlparse(self.database_url)
        database_name = parsed.path.lstrip("/")
        if parsed.hostname not in {"127.0.0.1", "localhost"}:
            raise RuntimeError("test schema reset is restricted to localhost")
        if not database_name.endswith("_test"):
            raise RuntimeError("test schema reset requires a *_test database")
        with self._connect() as connection:
            connection.execute("DROP SCHEMA public CASCADE")
            connection.execute("CREATE SCHEMA public")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    runner = MigrationRunner(args.database_url)
    if args.check:
        current = runner.current_head()
        if current != runner.expected_head:
            raise SystemExit(
                f"migration head mismatch: current={current}, "
                f"expected={runner.expected_head}"
            )
        print(current)
        return
    applied = runner.apply_all()
    print(
        f"migration_head={runner.current_head()} "
        f"applied={','.join(applied) if applied else 'none'}"
    )


if __name__ == "__main__":
    main()
