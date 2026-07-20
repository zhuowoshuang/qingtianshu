"""Typed operational settings stored in the primary database.

Database connectivity and cryptographic bootstrap secrets remain environment
configuration because the application needs them before it can read settings.
Only non-secret, runtime-switchable controls belong here.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.setting import Setting


RUNTIME_SETTING_DEFAULTS: dict[str, tuple[str, str]] = {
    "runtime.async_backtest_enabled": ("false", "使用 Redis 持久队列和独立 Worker 执行回测"),
    "runtime.startup_sync_enabled": ("false", "启动时同步证券与研报数据"),
    "runtime.startup_full_score_signal": ("false", "启动时重算全量评分与信号"),
    "runtime.scheduler_enabled": ("false", "启用进程内每日调度器；多实例生产环境应保持关闭"),
}


def get_runtime_value(db: Session, key: str) -> str:
    if key not in RUNTIME_SETTING_DEFAULTS:
        raise KeyError(f"unsupported runtime setting: {key}")
    row = db.query(Setting).filter(Setting.key == key).first()
    return row.value if row and row.value is not None else RUNTIME_SETTING_DEFAULTS[key][0]


def get_runtime_bool(db: Session, key: str) -> bool:
    return get_runtime_value(db, key).strip().lower() in {"1", "true", "yes", "on"}


def set_runtime_values(db: Session, values: dict[str, str]) -> dict[str, str]:
    normalized: dict[str, str] = {}
    for key, raw_value in values.items():
        if key not in RUNTIME_SETTING_DEFAULTS:
            raise KeyError(f"unsupported runtime setting: {key}")
        value = "true" if str(raw_value).strip().lower() in {"1", "true", "yes", "on"} else "false"
        row = db.query(Setting).filter(Setting.key == key).first()
        if row is None:
            row = Setting(key=key, description=RUNTIME_SETTING_DEFAULTS[key][1])
            db.add(row)
        row.value = value
        normalized[key] = value
    db.commit()
    return normalized


def list_runtime_settings(db: Session) -> dict[str, dict[str, str]]:
    return {
        key: {"value": get_runtime_value(db, key), "description": description}
        for key, (_, description) in RUNTIME_SETTING_DEFAULTS.items()
    }
