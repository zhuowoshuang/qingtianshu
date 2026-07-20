"""sourceMode circuit 隔离测试。"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture(autouse=True)
def _isolate_circuit_state(tmp_path, monkeypatch):
    """每个测试用独立 circuit 状态文件，避免污染。"""
    from app.services.data_provider import proxy_circuit_breaker as cb
    state_path = tmp_path / "circuit.json"
    monkeypatch.setattr(cb, "_STATE_PATH", state_path)
    monkeypatch.setattr(cb, "_LEGACY_STATE_PATH", tmp_path / "legacy.json")
    yield
    # 清理
    if state_path.exists():
        state_path.unlink()


def test_official_and_proxy_use_different_keys():
    """official 和 proxy 使用不同 circuit key。"""
    from app.services.data_provider.proxy_circuit_breaker import build_circuit_key
    off_key = build_circuit_key("official", "api.tushare.pro", "daily_basic")
    proxy_key = build_circuit_key("proxy", "https://tu.brze.top", "daily_basic")
    assert off_key != proxy_key
    assert off_key == "official:api.tushare.pro:daily_basic"
    assert proxy_key == "proxy:tu.brze.top:daily_basic"


def test_official_open_does_not_block_proxy():
    """official circuit open 不影响 proxy circuit。"""
    from app.services.data_provider import proxy_circuit_breaker as cb
    off_key = cb.build_circuit_key("official", "api.tushare.pro", "daily_basic")
    proxy_key = cb.build_circuit_key("proxy", "https://tu.brze.top", "daily_basic")
    # 让 official 失败到 open
    cb.record_failure("rate limit exceeded", key=off_key)
    cb.record_failure("rate limit exceeded", key=off_key)
    assert cb.snapshot(key=off_key)["status"] == "open"
    # proxy 仍 closed，allow_request 通过
    assert cb.snapshot(key=proxy_key)["status"] == "closed"
    assert cb.allow_request(key=proxy_key) is True


def test_proxy_open_does_not_block_official():
    """proxy circuit open 不影响 official circuit。"""
    from app.services.data_provider import proxy_circuit_breaker as cb
    off_key = cb.build_circuit_key("official", "api.tushare.pro", "daily_basic")
    proxy_key = cb.build_circuit_key("proxy", "https://tu.brze.top", "daily_basic")
    cb.record_failure("invalid tenant key", key=proxy_key)
    assert cb.snapshot(key=proxy_key)["status"] == "open"
    assert cb.snapshot(key=proxy_key)["lastFailureType"] == "auth_error"
    # official 仍 closed
    assert cb.snapshot(key=off_key)["status"] == "closed"
    assert cb.allow_request(key=off_key) is True


def test_invalid_tenant_key_classified_auth_error():
    """invalid tenant key → auth_error（proxy 脚本层映射为 proxy_auth_error）。"""
    from app.services.data_provider.proxy_circuit_breaker import _classify_error
    assert _classify_error("invalid tenant key") == "auth_error"
    assert _classify_error("Invalid token") == "auth_error"
    assert _classify_error("authentication failed") == "auth_error"


def test_rate_limit_classified_rate_limited():
    """rate limit / 频率超限 → rate_limited。"""
    from app.services.data_provider.proxy_circuit_breaker import _classify_error
    assert _classify_error("rate limit exceeded") == "rate_limited"
    assert _classify_error("too many requests") == "rate_limited"
    assert _classify_error("抱歉，您访问接口(daily_basic)频率超限(1次/分钟)") == "rate_limited"
    assert _classify_error("频率超限") == "rate_limited"


def test_snapshot_includes_source_mode_fields():
    """snapshot 输出包含 sourceMode/endpointHost/apiName。"""
    from app.services.data_provider import proxy_circuit_breaker as cb
    key = cb.build_circuit_key("proxy", "https://tu.brze.top", "daily_basic")
    snap = cb.snapshot(key=key)
    assert snap["circuitKey"] == key
    assert "sourceMode" in snap
    assert "endpointHost" in snap
    assert "apiName" in snap


def test_snapshot_all_does_not_deadlock():
    """Reading all circuit states must never block the status endpoint."""
    from app.services.data_provider import proxy_circuit_breaker as cb

    key = cb.build_circuit_key("official", "api.tushare.pro", "daily")
    cb.record_success(key=key, duration_ms=12)
    result: list[dict] = []

    worker = threading.Thread(target=lambda: result.append(cb.snapshot_all()), daemon=True)
    worker.start()
    worker.join(timeout=1)

    assert not worker.is_alive(), "snapshot_all deadlocked while re-entering the circuit lock"
    assert result and result[0][key]["status"] == "closed"


def test_repeated_empty_responses_open_a_bounded_cooldown():
    from app.services.data_provider import proxy_circuit_breaker as cb

    key = cb.build_circuit_key("official", "api.tushare.pro", "daily")
    cb.record_empty(key=key)
    cb.record_empty(key=key)
    assert cb.allow_request(key=key) is True

    cb.record_empty(key=key)
    snap = cb.snapshot(key=key)

    assert snap["status"] == "open"
    assert snap["consecutiveEmptyCount"] == 3
    assert cb.allow_request(key=key) is False


def test_success_resets_consecutive_empty_responses():
    from app.services.data_provider import proxy_circuit_breaker as cb

    key = cb.build_circuit_key("official", "api.tushare.pro", "daily")
    cb.record_empty(key=key)
    cb.record_empty(key=key)
    cb.record_success(key=key)

    snap = cb.snapshot(key=key)
    assert snap["status"] == "closed"
    assert snap["consecutiveEmptyCount"] == 0


def test_legacy_state_migration_no_delete(tmp_path, monkeypatch):
    """旧单状态文件存在时被读取迁移，但不被删除。"""
    from app.services.data_provider import proxy_circuit_breaker as cb
    legacy = tmp_path / "legacy.json"
    new_state = tmp_path / "circuit.json"
    legacy.write_text('{"status":"open","failure_count":3,"next_allowed_at":1,"history":[false]}', encoding="utf-8")
    monkeypatch.setattr(cb, "_LEGACY_STATE_PATH", legacy)
    monkeypatch.setattr(cb, "_STATE_PATH", new_state)
    # 触发迁移读取
    key = cb.build_circuit_key("official", "api.tushare.pro", "default")
    snap = cb.snapshot(key=key)
    # 旧文件仍存在
    assert legacy.exists()
    # 迁移后新文件存在
    assert new_state.exists()
    # 旧状态被合并
    assert snap["failureCount"] == 3


def test_proxy_auth_error_mapping_in_backfill():
    """backfill _fetch_live_daily_basic 把 proxy auth_error 映射为 proxy_auth_error。"""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    from backfill_strategy_pool_market_fields import _classify_live_error
    # 基础分类仍为 auth_error
    assert _classify_live_error("invalid tenant key") == "auth_error"
    assert _classify_live_error("invalid token") == "auth_error"
    assert _classify_live_error("频率超限(1次/分钟)") == "rate_limited"
