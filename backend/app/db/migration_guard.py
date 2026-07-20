"""Production schema version guard."""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Engine


# Keep this value aligned with the Alembic head shipped in the same release.
# Production startup must fail closed when application code and schema differ.
EXPECTED_SCHEMA_REVISION = "f7b8c9d0e1a2"


def assert_schema_current(engine: Engine) -> None:
    try:
        with engine.connect() as connection:
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    except Exception as exc:
        raise RuntimeError("生产数据库尚未执行 Alembic 迁移，拒绝启动应用") from exc
    if revision != EXPECTED_SCHEMA_REVISION:
        raise RuntimeError(
            f"生产数据库版本不匹配: current={revision or 'none'}, expected={EXPECTED_SCHEMA_REVISION}"
        )
