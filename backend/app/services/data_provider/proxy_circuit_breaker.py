"""Tushare sourceMode 隔离的 circuit breaker。

按 `sourceMode:endpointHost:apiName` 隔离熔断状态：
- official:api.tushare.pro:daily_basic 与 proxy:tu.brze.top:daily_basic 互不影响。
- 旧的单状态文件 proxy_circuit_state.json 兼容读取并迁移为新结构（不删除旧文件）。
- 新状态文件 proxy_circuit_state_keyed.json 保存 dict{key: state}。

分类规则：
- invalid tenant key / invalid token / authentication failed → auth_error
  - proxy 模式额外暴露 proxy_auth_error（在脚本层做映射）
- rate limit / too many / 频率超限 / 超限 / 限流 → rate_limited
- timeout → timeout
- ssl/eof/connection → network_error
- 其它 → unknown（不再用于 rows=0，rows=0 由调用方标 empty_response）
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse

# 中英文关键字统一
_RATE_LIMIT_KEYWORDS = (
    "rate limit", "too many requests", "server refused",
    "unauthorized access attempts", "remaining", "exceeded", "frequency",
    "频率超限", "频次", "超限", "限流", "请求过于频繁",
)
_AUTH_ERROR_KEYWORDS = (
    "invalid tenant key", "invalid token", "authentication failed",
    "认证失败", "无效", "租户",
)

_COOLDOWN_RATE_LIMIT = 180
_COOLDOWN_AUTH_ERROR = 600
_COOLDOWN_EMPTY_RESPONSE = 900
_MAX_CONSECUTIVE_EMPTY_RESPONSES = 3
_LEGACY_STATE_PATH = Path(__file__).resolve().parents[2] / "data_cache" / "proxy_circuit_state.json"
_STATE_PATH = Path(__file__).resolve().parents[2] / "data_cache" / "proxy_circuit_state_keyed.json"
_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)


@dataclass
class ProxyCircuitState:
    status: str = "closed"
    opened_at: float = 0.0
    next_allowed_at: float = 0.0
    last_error: str = ""
    last_failure_type: str = ""
    failure_count: int = 0
    success_count: int = 0
    empty_rows_count: int = 0
    consecutive_empty_count: int = 0
    max_duration_ms: int = 0
    last_check_at: float = 0.0
    history: list[bool] = field(default_factory=list)
    # 新增 sourceMode 维度（旧文件迁移时回填）
    source_mode: str = ""
    endpoint_host: str = ""
    api_name: str = ""


# snapshot_all() intentionally composes snapshot() for a consistent payload.
# A re-entrant lock prevents the diagnostic/status path from deadlocking while
# retaining process-local serialization for state-file reads and writes.
_lock = threading.RLock()
_history_window = 20


def _host_from_endpoint(endpoint: str) -> str:
    if not endpoint:
        return ""
    if endpoint.startswith(("http://", "https://")):
        parsed = urlparse(endpoint)
        return parsed.hostname or endpoint
    return endpoint  # 如 api.tushare.pro


def build_circuit_key(source_mode: str, endpoint: str, api_name: str) -> str:
    """构造 circuit key：sourceMode:endpointHost:apiName。"""
    host = _host_from_endpoint(endpoint)
    return f"{source_mode or 'official'}:{host or 'unknown'}:{api_name or 'default'}"


def _load_all_states() -> dict[str, dict]:
    """读取 keyed 状态文件 + 兼容迁移旧单状态文件。"""
    states: dict[str, dict] = {}
    # 新文件
    if _STATE_PATH.exists():
        try:
            states = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
            if not isinstance(states, dict):
                states = {}
        except Exception:
            states = {}
    # 旧文件迁移（不删除旧文件，读一次合并进来）
    if _LEGACY_STATE_PATH.exists() and not states:
        try:
            legacy = json.loads(_LEGACY_STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(legacy, dict) and "status" in legacy:
                # 旧文件无 sourceMode 维度，归到 official:api.tushare.pro:default
                legacy.setdefault("source_mode", "official")
                legacy.setdefault("endpoint_host", "api.tushare.pro")
                legacy.setdefault("api_name", "default")
                key = build_circuit_key("official", "api.tushare.pro", "default")
                states[key] = legacy
                _save_all_states(states)
        except Exception:
            pass
    return states


def _save_all_states(states: dict[str, dict]) -> None:
    _STATE_PATH.write_text(json.dumps(states, ensure_ascii=False), encoding="utf-8")


def _load_state(key: str) -> ProxyCircuitState:
    states = _load_all_states()
    payload = states.get(key)
    if not payload:
        return ProxyCircuitState()
    try:
        # 容错：history 可能缺失
        payload = {k: v for k, v in payload.items() if k in ProxyCircuitState.__dataclass_fields__}
        return ProxyCircuitState(**payload)
    except Exception:
        return ProxyCircuitState()


def _save_state(key: str, state: ProxyCircuitState) -> None:
    """无锁写入单 key 状态（调用方必须已持有 _lock，避免重入死锁）。"""
    states = _load_all_states()
    states[key] = asdict(state)
    _save_all_states(states)


def _save_state_locked(key: str, state: ProxyCircuitState) -> None:
    """加锁版本，供无锁上下文调用。"""
    with _lock:
        _save_state(key, state)


def _classify_error(error: str) -> str:
    lowered = (error or "").lower()
    raw = error or ""
    for keyword in _AUTH_ERROR_KEYWORDS:
        if keyword in lowered or keyword in raw:
            return "auth_error"
    for keyword in _RATE_LIMIT_KEYWORDS:
        if keyword in lowered or keyword in raw:
            return "rate_limited"
    if "timeout" in lowered:
        return "timeout"
    if "ssl" in lowered or "eof" in lowered or "connection" in lowered:
        return "network_error"
    return "unknown"


def _append_history(state: ProxyCircuitState, ok: bool) -> None:
    state.history.append(ok)
    if len(state.history) > _history_window:
        state.history = state.history[-_history_window:]


# ── 兼容旧 API（无 key 参数，默认 official:api.tushare.pro:default）──
def allow_request(key: str | None = None) -> bool:
    with _lock:
        k = key or build_circuit_key("official", "api.tushare.pro", "default")
        state = _load_state(k)
        now = time.time()
        if state.status == "open":
            if now >= state.next_allowed_at:
                state.status = "half_open"
                _save_state(k, state)
                return True
            return False
        return True


def record_success(key: str | None = None, duration_ms: int = 0) -> None:
    with _lock:
        k = key or build_circuit_key("official", "api.tushare.pro", "default")
        state = _load_state(k)
        state.status = "closed"
        state.failure_count = 0
        state.consecutive_empty_count = 0
        state.last_error = ""
        state.last_failure_type = ""
        state.success_count += 1
        state.last_check_at = time.time()
        state.max_duration_ms = max(state.max_duration_ms, duration_ms)
        _append_history(state, True)
        _save_state(k, state)


def record_empty(key: str | None = None, duration_ms: int = 0) -> None:
    with _lock:
        k = key or build_circuit_key("official", "api.tushare.pro", "default")
        state = _load_state(k)
        state.empty_rows_count += 1
        state.consecutive_empty_count += 1
        state.last_check_at = time.time()
        state.max_duration_ms = max(state.max_duration_ms, duration_ms)
        _append_history(state, False)
        if state.consecutive_empty_count >= _MAX_CONSECUTIVE_EMPTY_RESPONSES:
            state.status = "open"
            state.opened_at = time.time()
            state.next_allowed_at = state.opened_at + _COOLDOWN_EMPTY_RESPONSE
            state.last_failure_type = "empty_response"
            state.last_error = "rows=0"
        _save_state(k, state)


def record_failure(error: str, key: str | None = None, duration_ms: int = 0) -> None:
    with _lock:
        k = key or build_circuit_key("official", "api.tushare.pro", "default")
        state = _load_state(k)
        state.failure_count += 1
        state.consecutive_empty_count = 0
        state.last_error = (error or "")[:200]
        state.last_failure_type = _classify_error(error)
        state.last_check_at = time.time()
        state.max_duration_ms = max(state.max_duration_ms, duration_ms)
        _append_history(state, False)

        should_open = False
        cooldown = _COOLDOWN_RATE_LIMIT
        if state.last_failure_type == "auth_error":
            should_open = True
            cooldown = _COOLDOWN_AUTH_ERROR
        elif state.failure_count >= 2 or state.last_failure_type == "rate_limited":
            should_open = True
        if should_open:
            state.status = "open"
            state.opened_at = time.time()
            state.next_allowed_at = state.opened_at + cooldown
        _save_state(k, state)


def reset(key: str | None = None) -> None:
    with _lock:
        if key is None:
            # 重置全部
            _save_all_states({})
        else:
            states = _load_all_states()
            states.pop(key, None)
            _save_all_states(states)


def snapshot(key: str | None = None) -> dict:
    """读取单个 key 的状态。无 key 时返回默认 key 状态（兼容旧调用）。"""
    with _lock:
        k = key or build_circuit_key("official", "api.tushare.pro", "default")
        state = _load_state(k)
        now = time.time()
        status = state.status
        if status == "open" and now >= state.next_allowed_at:
            status = "half_open"

        total = len(state.history)
        failures = len([item for item in state.history if not item])
        failure_rate = round(failures / total, 4) if total else 0.0
        return {
            "circuitKey": k,
            "sourceMode": state.source_mode or k.split(":")[0],
            "endpointHost": state.endpoint_host or (k.split(":")[1] if ":" in k else ""),
            "apiName": state.api_name or (k.split(":")[2] if k.count(":") >= 2 else ""),
            "status": status,
            "openedAt": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(state.opened_at)) if state.opened_at else None,
            "coolDownUntil": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(state.next_allowed_at)) if state.next_allowed_at else None,
            "nextAllowedAt": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(state.next_allowed_at)) if state.next_allowed_at else None,
            "lastError": state.last_error or None,
            "lastFailureType": state.last_failure_type or None,
            "failureCount": state.failure_count,
            "successCount": state.success_count,
            "emptyRowsCount": state.empty_rows_count,
            "consecutiveEmptyCount": state.consecutive_empty_count,
            "failureRate": failure_rate,
            "maxDurationMs": state.max_duration_ms,
            "lastCheckAt": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(state.last_check_at)) if state.last_check_at else "",
            "timeoutRisk": state.max_duration_ms >= 15000,
            "statePath": str(_STATE_PATH),
        }


def snapshot_all() -> dict[str, dict]:
    """读取所有 key 的状态快照（用于诊断对比 official/proxy 隔离）。"""
    with _lock:
        states = _load_all_states()
        result: dict[str, dict] = {}
        for k in states:
            result[k] = snapshot(key=k)
        return result
