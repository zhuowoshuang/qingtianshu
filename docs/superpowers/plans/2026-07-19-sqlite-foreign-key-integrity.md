# SQLite Foreign Key Integrity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Preserve the three orphaned reflection records, remove only their invalid source references, enforce SQLite foreign keys, and block dirty SQLite databases before PostgreSQL import.

**Architecture:** A forward-only Alembic data repair clears invalid nullable references without inventing parent records. A single SQLAlchemy Engine connect listener enforces the same SQLite foreign-key behavior in the application and tests, while the import preflight validates both file integrity and referential integrity before opening a target transaction.

**Tech Stack:** Python 3.12, SQLAlchemy 2, Alembic, SQLite, PostgreSQL migration utility, pytest.

## Global Constraints

- Preserve every `reflection_sessions` row and every field except an invalid `source_memory_id`.
- Never print reflection text, memory text, credentials, tokens, or complete rows in migration diagnostics.
- Do not change financial calculations, API schemas, frontend behavior, authorization, or unrelated tables.
- The data repair is forward-only; downgrade must not recreate invalid references.
- All production-code behavior changes follow red-green-refactor TDD.

---

### Task 1: Forward-only orphan-reference repair migration

**Files:**
- Create: `backend/tests/test_sqlite_foreign_key_repair_migration.py`
- Create: `backend/alembic/versions/a9d4e5f6b7c8_repair_orphan_memory_references.py`

**Interfaces:**
- Consumes: Alembic `op.get_bind()` and the existing nullable `reflection_sessions.source_memory_id` foreign key.
- Produces: Alembic revision `a9d4e5f6b7c8`, revising `f7b8c9d0e1a2`, with idempotent `upgrade()` and forward-only `downgrade()`.

- [ ] **Step 1: Write the failing migration tests**

```python
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import sqlalchemy as sa


MIGRATION_PATH = Path(__file__).parents[1] / "alembic" / "versions" / "a9d4e5f6b7c8_repair_orphan_memory_references.py"


def _load_migration():
    spec = spec_from_file_location("fk_repair_migration", MIGRATION_PATH)
    module = module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def _schema(connection):
    connection.execute(sa.text("CREATE TABLE memory_entries (id INTEGER PRIMARY KEY)"))
    connection.execute(sa.text("CREATE TABLE reflection_sessions (id INTEGER PRIMARY KEY, original_text TEXT NOT NULL, source_memory_id INTEGER NULL REFERENCES memory_entries(id))"))


def test_upgrade_preserves_reflection_and_clears_only_orphan_reference():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        _schema(connection)
        connection.execute(sa.text("INSERT INTO reflection_sessions VALUES (11, 'preserve-me', 10)"))
        migration = _load_migration()
        migration.op.get_bind = lambda: connection
        migration.upgrade()
        row = connection.execute(sa.text("SELECT id, original_text, source_memory_id FROM reflection_sessions")).one()
        assert tuple(row) == (11, "preserve-me", None)


def test_upgrade_preserves_valid_reference_and_is_idempotent():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        _schema(connection)
        connection.execute(sa.text("INSERT INTO memory_entries VALUES (10)"))
        connection.execute(sa.text("INSERT INTO reflection_sessions VALUES (11, 'preserve-me', 10)"))
        migration = _load_migration()
        migration.op.get_bind = lambda: connection
        migration.upgrade()
        migration.upgrade()
        row = connection.execute(sa.text("SELECT source_memory_id FROM reflection_sessions WHERE id=11")).scalar_one()
        assert row == 10
```

- [ ] **Step 2: Run the migration tests and verify RED**

Run: `cd backend && python -m pytest tests/test_sqlite_foreign_key_repair_migration.py -q`

Expected: FAIL because `a9d4e5f6b7c8_repair_orphan_memory_references.py` does not exist.

- [ ] **Step 3: Implement the minimal forward-only migration**

```python
"""Repair orphan memory references without deleting reflection content.

Revision ID: a9d4e5f6b7c8
Revises: f7b8c9d0e1a2
"""
import logging

from alembic import op
import sqlalchemy as sa


revision = "a9d4e5f6b7c8"
down_revision = "f7b8c9d0e1a2"
branch_labels = None
depends_on = None
logger = logging.getLogger(__name__)


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if not {"reflection_sessions", "memory_entries"}.issubset(tables):
        return
    result = bind.execute(sa.text("""
        UPDATE reflection_sessions
        SET source_memory_id = NULL
        WHERE source_memory_id IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM memory_entries
              WHERE memory_entries.id = reflection_sessions.source_memory_id
          )
    """))
    remaining = bind.execute(sa.text("""
        SELECT COUNT(*) FROM reflection_sessions
        WHERE source_memory_id IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM memory_entries
              WHERE memory_entries.id = reflection_sessions.source_memory_id
          )
    """)).scalar_one()
    if remaining:
        raise RuntimeError(f"orphan memory reference repair incomplete: remaining={remaining}")
    logger.info("orphan memory reference repair completed rows=%s", max(result.rowcount, 0))


def downgrade() -> None:
    # Invalid parent references cannot be safely reconstructed.
    pass
```

- [ ] **Step 4: Run the migration tests and verify GREEN**

Run: `cd backend && python -m pytest tests/test_sqlite_foreign_key_repair_migration.py -q`

Expected: `2 passed`.

- [ ] **Step 5: Verify the Alembic graph**

Run: `cd backend && python -m alembic heads`

Expected: exactly `a9d4e5f6b7c8 (head)`.

- [ ] **Step 6: Commit Task 1**

```bash
git add backend/tests/test_sqlite_foreign_key_repair_migration.py backend/alembic/versions/a9d4e5f6b7c8_repair_orphan_memory_references.py
git commit -m "fix: repair orphan memory references"
```

---

### Task 2: Enforce SQLite foreign keys on every SQLAlchemy engine

**Files:**
- Create: `backend/tests/test_sqlite_foreign_key_enforcement.py`
- Modify: `backend/app/db/session.py`
- Modify: `backend/tests/conftest.py`

**Interfaces:**
- Consumes: SQLAlchemy `Engine` connect events and Python `sqlite3.Connection`.
- Produces: `configure_sqlite_connection(dbapi_connection) -> None`, registered once for all SQLAlchemy engines after `app.db.session` import.

- [ ] **Step 1: Write failing enforcement tests**

```python
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

import app.db.session  # registers the engine-wide SQLite listener


def test_sqlite_connections_enable_foreign_keys():
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1


def test_sqlite_rejects_new_orphan_reference():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE parents (id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE children (id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parents(id))"))
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO children (id, parent_id) VALUES (1, 999)"))
```

- [ ] **Step 2: Run enforcement tests and verify RED**

Run: `cd backend && python -m pytest tests/test_sqlite_foreign_key_enforcement.py -q`

Expected: first test reports `0 != 1` and orphan insert does not raise.

- [ ] **Step 3: Replace the engine-specific listener with an engine-wide checked listener**

Implement in `app/db/session.py`:

```python
import sqlite3
from sqlalchemy.engine import Engine


def configure_sqlite_connection(dbapi_connection) -> None:
    if not isinstance(dbapi_connection, sqlite3.Connection):
        return
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        enabled = cursor.execute("PRAGMA foreign_keys").fetchone()[0]
        if enabled != 1:
            raise RuntimeError("SQLite foreign key enforcement could not be enabled")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA cache_size=-200000")
        cursor.execute("PRAGMA mmap_size=268435456")
        cursor.execute("PRAGMA synchronous=1")
        cursor.execute("PRAGMA temp_store=MEMORY")
        cursor.execute("PRAGMA busy_timeout=5000")
    finally:
        cursor.close()


@event.listens_for(Engine, "connect")
def _configure_database_connection(dbapi_connection, _connection_record):
    configure_sqlite_connection(dbapi_connection)
```

Remove the old listener registered only on the global application `engine`. In `tests/conftest.py`, import `app.db.session` after bootstrapping `BACKEND_ROOT` so test-created engines use the same contract.

- [ ] **Step 4: Run enforcement and shared-fixture tests**

Run: `cd backend && python -m pytest tests/test_sqlite_foreign_key_enforcement.py tests/test_memory_review_workbench.py tests/test_memory_review_migration.py -q`

Expected: all selected tests pass with no foreign-key errors from valid fixtures.

- [ ] **Step 5: Commit Task 2**

```bash
git add backend/tests/test_sqlite_foreign_key_enforcement.py backend/app/db/session.py backend/tests/conftest.py
git commit -m "fix: enforce sqlite foreign keys"
```

---

### Task 3: Fail PostgreSQL import preflight on foreign-key violations

**Files:**
- Modify: `backend/tests/test_sqlite_postgres_migration_tool.py`
- Modify: `backend/scripts/migrate_sqlite_to_postgres.py`

**Interfaces:**
- Consumes: `_check_source(source: Engine) -> None`.
- Produces: a bounded `RuntimeError` containing only `table`, `rowid`, `parent`, and `fkid` for each reported violation.

- [ ] **Step 1: Write the failing dirty-source preflight test**

```python
import sqlite3
import pytest


def test_transfer_rejects_foreign_key_violations_before_target_changes(tmp_path):
    source_path = tmp_path / "dirty.db"
    raw = sqlite3.connect(source_path)
    raw.executescript("""
        PRAGMA foreign_keys=OFF;
        CREATE TABLE parents (id INTEGER PRIMARY KEY);
        CREATE TABLE children (id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parents(id), private_text TEXT);
        INSERT INTO children VALUES (7, 999, 'must-not-leak');
    """)
    raw.commit()
    raw.close()
    source = create_engine(f"sqlite:///{source_path}")
    target = create_engine(f"sqlite:///{tmp_path / 'target.db'}")
    target_meta = MetaData()
    Table("alembic_version", target_meta, Column("version_num", String(32), primary_key=True))
    Table("parents", target_meta, Column("id", Integer, primary_key=True))
    target_meta.create_all(target)
    with target.begin() as connection:
        connection.execute(target_meta.tables["alembic_version"].insert(), {"version_num": "head"})
        connection.execute(target_meta.tables["parents"].insert(), {"id": 1})

    with pytest.raises(RuntimeError) as captured:
        transfer(source, target, replace_target=True)

    message = str(captured.value)
    assert "foreign_key_check" in message
    assert "children" in message
    assert "parents" in message
    assert "must-not-leak" not in message
    with target.connect() as connection:
        assert connection.execute(select(target_meta.tables["parents"].c.id)).scalar_one() == 1
```

- [ ] **Step 2: Run the test and verify RED**

Run: `cd backend && python -m pytest tests/test_sqlite_postgres_migration_tool.py::test_transfer_rejects_foreign_key_violations_before_target_changes -q`

Expected: FAIL because `transfer()` currently accepts the dirty source and modifies the target.

- [ ] **Step 3: Add the bounded foreign-key preflight**

Replace `_check_source` with:

```python
def _check_source(source: Engine) -> None:
    with source.connect() as connection:
        result = connection.execute(text("PRAGMA integrity_check")).scalar_one()
        if result != "ok":
            raise RuntimeError(f"SQLite integrity_check failed: {result}")
        violations = connection.execute(text("PRAGMA foreign_key_check")).fetchall()
        if violations:
            summary = [
                {"table": row[0], "rowid": row[1], "parent": row[2], "fkid": row[3]}
                for row in violations[:100]
            ]
            raise RuntimeError(
                "SQLite foreign_key_check failed: "
                + json.dumps({"count": len(violations), "violations": summary}, ensure_ascii=True, separators=(",", ":"))
            )
```

- [ ] **Step 4: Run the complete migration-tool tests**

Run: `cd backend && python -m pytest tests/test_sqlite_postgres_migration_tool.py -q`

Expected: all migration-tool tests pass.

- [ ] **Step 5: Commit Task 3**

```bash
git add backend/tests/test_sqlite_postgres_migration_tool.py backend/scripts/migrate_sqlite_to_postgres.py
git commit -m "fix: block imports from inconsistent sqlite data"
```

---

### Task 4: Back up and migrate the current local database

**Files:**
- Runtime backup only: `backend/backups/stock_agent_before_fk_repair_<timestamp>.db`
- Runtime database only: `backend/stock_agent.db`

**Interfaces:**
- Consumes: Alembic revision `a9d4e5f6b7c8` and the current local SQLite database.
- Produces: a readable pre-migration backup, current Alembic head, and zero foreign-key violations.

- [ ] **Step 1: Capture a privacy-safe pre-migration baseline**

Run from `backend`:

```powershell
@'
import sqlite3
db=sqlite3.connect('stock_agent.db')
print('integrity', db.execute('pragma integrity_check').fetchone()[0])
print('foreign_key_violations', len(db.execute('pragma foreign_key_check').fetchall()))
print('reflection_rows', db.execute('select count(*) from reflection_sessions').fetchone()[0])
print('orphan_source_references', db.execute('select count(*) from reflection_sessions r where r.source_memory_id is not null and not exists (select 1 from memory_entries m where m.id=r.source_memory_id)').fetchone()[0])
'@ | python -
```

Expected: integrity `ok`, foreign-key violations `3`, orphan source references `3`.

- [ ] **Step 2: Create and verify a timestamped backup using SQLite backup API**

Run: `cd backend && python -c "import datetime,sqlite3,pathlib; stamp=datetime.datetime.now().strftime('%Y%m%dT%H%M%S'); dst=pathlib.Path('backups')/f'stock_agent_before_fk_repair_{stamp}.db'; dst.parent.mkdir(exist_ok=True); src=sqlite3.connect('stock_agent.db'); out=sqlite3.connect(dst); src.backup(out); out.close(); src.close(); verify=sqlite3.connect(dst); assert verify.execute('pragma integrity_check').fetchone()[0]=='ok'; verify.close(); print(dst)"`

Expected: one explicit backup path and exit code 0.

- [ ] **Step 3: Apply the migration**

Run: `cd backend && python -m alembic upgrade head`

Expected: migration completes at `a9d4e5f6b7c8` and reports three repaired references.

- [ ] **Step 4: Verify data preservation and referential integrity**

Run the Step 1 command again, then run `cd backend && python -m alembic current`.

Expected: the reflection row count is unchanged, orphan source references are `0`, `foreign_key_check` is `0`, and Alembic current is `a9d4e5f6b7c8 (head)`.

---

### Task 5: Regression and release evidence

**Files:**
- Modify only if results require correction: `docs/production-public-deployment.md`

**Interfaces:**
- Consumes: Tasks 1-4.
- Produces: fresh verification evidence for affected tests, full backend regression, migration graph, and database integrity.

- [ ] **Step 1: Run the focused integrity suite**

Run: `cd backend && python -m pytest tests/test_sqlite_foreign_key_repair_migration.py tests/test_sqlite_foreign_key_enforcement.py tests/test_sqlite_postgres_migration_tool.py tests/test_memory_review_migration.py tests/test_memory_review_workbench.py -q`

Expected: all focused tests pass.

- [ ] **Step 2: Run the full backend regression**

Run: `cd backend && python -m pytest -q`

Expected: no failures; the pre-change baseline is 469 passed and 2 skipped.

- [ ] **Step 3: Verify migration and database state**

Run: `cd backend && python -m alembic heads && python -m alembic current && python -c "import sqlite3; db=sqlite3.connect('stock_agent.db'); assert db.execute('pragma integrity_check').fetchone()[0]=='ok'; assert not db.execute('pragma foreign_key_check').fetchall(); print('sqlite integrity and foreign keys: ok')"`

Expected: one head/current revision `a9d4e5f6b7c8` and the final success message.

- [ ] **Step 4: Review the scoped diff**

Run: `git diff --check && git status --short && git diff -- backend/app/db/session.py backend/scripts/migrate_sqlite_to_postgres.py backend/alembic/versions/a9d4e5f6b7c8_repair_orphan_memory_references.py backend/tests/test_sqlite_foreign_key_repair_migration.py backend/tests/test_sqlite_foreign_key_enforcement.py backend/tests/test_sqlite_postgres_migration_tool.py backend/tests/conftest.py`

Expected: no whitespace errors and no unrelated source changes introduced by this work package.

- [ ] **Step 5: Record the production-only remaining verification**

Do not claim PostgreSQL migration verified on this workstation. The remaining manual command on a Docker/Linux release host is:

```sh
scripts/production/preflight.sh
docker compose --env-file infra/.env.production -f infra/docker-compose.production.yml run --rm sqlite-import
docker compose --env-file infra/.env.production -f infra/docker-compose.production.yml run --rm api python -c "from sqlalchemy import text; from app.db.session import engine; print(engine.connect().execute(text('select 1')).scalar_one())"
```

Expected: preflight passes, import evidence reports matched row counts, and PostgreSQL returns `1`.
