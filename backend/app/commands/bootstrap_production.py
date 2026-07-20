"""Apply idempotent non-secret runtime switches required by production."""
from __future__ import annotations

from app.core.config import settings
from app.db.migration_guard import assert_schema_current
from app.db.session import SessionLocal, engine
from app.services.runtime_settings import set_runtime_values


def main() -> int:
    if settings.APP_ENV != "production":
        raise RuntimeError("bootstrap_production only runs with APP_ENV=production")
    assert_schema_current(engine)
    db = SessionLocal()
    try:
        values = set_runtime_values(
            db,
            {
                "runtime.async_backtest_enabled": "true",
                "runtime.startup_sync_enabled": "false",
                "runtime.startup_full_score_signal": "false",
                "runtime.scheduler_enabled": "false",
            },
        )
        print(values)
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
