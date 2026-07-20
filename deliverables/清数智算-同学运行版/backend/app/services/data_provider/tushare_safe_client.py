from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv

from app.core.config import settings

from . import proxy_circuit_breaker

logger = logging.getLogger(__name__)

_ENV_PATH = Path(__file__).resolve().parents[3] / ".env"
load_dotenv(_ENV_PATH, override=False)

_token: str = ""
_http_url: str = ""
_pro = None
_pro_http_url: str = ""  # _pro 绑定的 http_url，用于检测是否需重建 client
_initialized = False
_config_loaded = False
_last_request_time = 0.0
_min_interval_seconds = 0.8


@dataclass
class SafeTushareResult:
    ok: bool
    data: Any = None
    error: str = ""
    empty: bool = False
    blocked_by_circuit: bool = False
    duration_ms: int = 0
    circuit_key: str = ""
    token_expired: bool = False
    quota_exhausted: bool = False


def _read_env_file_values() -> dict[str, str]:
    if not _ENV_PATH.exists():
        return {}
    values: dict[str, str] = {}
    for line in _ENV_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _ensure_config() -> None:
    global _token, _http_url, _config_loaded
    if _config_loaded:
        return

    _config_loaded = True
    file_values = _read_env_file_values()
    _token = (settings.TUSHARE_TOKEN or os.getenv("TUSHARE_TOKEN") or file_values.get("TUSHARE_TOKEN") or "").strip()
    _http_url = (settings.TUSHARE_HTTP_URL or os.getenv("TUSHARE_HTTP_URL") or file_values.get("TUSHARE_HTTP_URL") or "").strip()


def refresh_config() -> None:
    global _initialized, _config_loaded, _pro, _pro_http_url
    _initialized = False
    _config_loaded = False
    _pro = None
    _pro_http_url = ""
    _ensure_config()


def has_token() -> bool:
    _ensure_config()
    return bool(_token)


def get_proxy_configured() -> bool:
    _ensure_config()
    return bool(_http_url)


def get_proxy_host() -> str:
    _ensure_config()
    if not _http_url:
        return ""
    parsed = urlparse(_http_url)
    if parsed.scheme and parsed.hostname:
        return f"{parsed.scheme}://{parsed.hostname}"
    return ""


def resolve_source_mode(*, cli_source_mode: str | None = None, cli_http_url: str | None = None,
                        ignore_env_http_url: bool = False) -> tuple[str, str, str]:
    """统一解析 sourceMode / endpoint / httpUrlFrom（不改 .env，不持久化）。

    返回 (sourceMode, endpoint, httpUrlFrom)。
    - cli_source_mode=official → 强制 api.tushare.pro，忽略 env http_url
    - cli_source_mode=proxy → cli_http_url 优先，否则 env TUSHARE_HTTP_URL
    - cli_source_mode=None → 若 env 有 http_url 且未 ignore → proxy，否则 official
    httpUrlFrom ∈ {cli, env, default}
    """
    _ensure_config()
    if cli_source_mode == "official":
        return "official", "api.tushare.pro", "default"
    if cli_source_mode == "proxy":
        if cli_http_url:
            return "proxy", cli_http_url, "cli"
        if _http_url and not ignore_env_http_url:
            return "proxy", _http_url, "env"
        # proxy 但无 http_url → 调用方应判 FAIL_CONFIG
        return "proxy", "", "missing"
    # 未显式指定 source_mode
    if _http_url and not ignore_env_http_url:
        return "proxy", _http_url, "env"
    return "official", "api.tushare.pro", "default"


def get_circuit_key(source_mode: str, endpoint: str, api_name: str) -> str:
    return proxy_circuit_breaker.build_circuit_key(source_mode, endpoint, api_name)


def _rate_limit() -> None:
    global _last_request_time
    now = time.time()
    elapsed = now - _last_request_time
    if elapsed < _min_interval_seconds:
        time.sleep(_min_interval_seconds - elapsed)
    _last_request_time = time.time()


def _get_pro(http_url_override: str = ""):
    """初始化 pro client。http_url_override 用于命令行临时指定代理 URL。

    不修改 .env，不修改全局 _http_url。override 改变时重建 client。
    """
    global _initialized, _pro, _pro_http_url
    _ensure_config()
    effective_url = http_url_override if http_url_override is not None else _http_url
    # 若 override 变化，强制重建
    if _initialized and _pro is not None and _pro_http_url == effective_url:
        return _pro
    _pro_http_url = effective_url
    _initialized = True
    if not _token:
        return None
    try:
        import tushare as ts

        if effective_url:
            from tushare.pro import client as ts_client
            ts_client.DataApi._DataApi__http_url = effective_url
        else:
            # official 模式：清掉之前可能设置的代理 URL
            try:
                from tushare.pro import client as ts_client
                if hasattr(ts_client.DataApi, "_DataApi__http_url"):
                    ts_client.DataApi._DataApi__http_url = "http://api.tushare.pro"
            except Exception:
                pass
        ts.set_token(_token)
        _pro = ts.pro_api()
        return _pro
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Tushare init failed: %s", exc)
        _pro = None
        return None


def safe_call_tushare_api(
    api_name: str,
    *,
    use_circuit_breaker: bool = True,
    source_mode: str = "official",
    endpoint: str = "api.tushare.pro",
    http_url_override: str = "",
    circuit_key: str | None = None,
    **kwargs,
) -> SafeTushareResult:
    """安全调用 Tushare API，circuit 按 sourceMode+endpoint+apiName 隔离。"""
    key = circuit_key or proxy_circuit_breaker.build_circuit_key(source_mode, endpoint, api_name)
    if use_circuit_breaker and not proxy_circuit_breaker.allow_request(key=key):
        return SafeTushareResult(
            ok=False,
            error=f"circuit open for {key}",
            blocked_by_circuit=True,
            circuit_key=key,
        )

    pro = _get_pro(http_url_override=http_url_override)
    if pro is None:
        return SafeTushareResult(ok=False, error="TUSHARE_TOKEN not configured or client unavailable", circuit_key=key)

    fn = getattr(pro, api_name, None)
    if fn is None:
        return SafeTushareResult(ok=False, error=f"unknown tushare api: {api_name}", circuit_key=key)

    started_at = time.time()
    try:
        _rate_limit()
        data = fn(**kwargs)
        duration_ms = int((time.time() - started_at) * 1000)
        if data is None or getattr(data, "empty", False):
            proxy_circuit_breaker.record_empty(key=key, duration_ms=duration_ms)
            return SafeTushareResult(ok=False, data=data, empty=True, error="rows=0", duration_ms=duration_ms, circuit_key=key)

        proxy_circuit_breaker.record_success(key=key, duration_ms=duration_ms)
        return SafeTushareResult(ok=True, data=data, duration_ms=duration_ms, circuit_key=key)
    except Exception as exc:
        duration_ms = int((time.time() - started_at) * 1000)
        err_text = str(exc)[:200]
        # token 失效/配额耗尽特化标记，调用方可据 token_expired/ quota_exhausted 降级而非重试
        token_expired = any(s in err_text for s in ("token", "auth", "401", "403", "expired", "无效", "鉴权"))
        quota_exhausted = any(s in err_text for s in ("429", "limit", "quota", "额度", "限流", "配额"))
        if token_expired:
            refresh_config()  # 强制重读 token，下次调用重新鉴权
        logger.warning(
            "tushare call %s failed: %s | token_expired=%s quota_exhausted=%s",
            api_name, err_text, token_expired, quota_exhausted,
        )
        proxy_circuit_breaker.record_failure(err_text, key=key, duration_ms=duration_ms)
        return SafeTushareResult(
            ok=False, error=err_text, duration_ms=duration_ms, circuit_key=key,
            token_expired=token_expired, quota_exhausted=quota_exhausted,
        )
