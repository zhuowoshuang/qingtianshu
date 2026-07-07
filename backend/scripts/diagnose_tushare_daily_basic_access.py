"""Tushare daily_basic 接入诊断脚本（只读，绕过 SDK，直连 HTTP API 读原始 JSON）。

目标：
  区分 rows=0 的真正根因——权限/认证/字段/日期/样本/sourceMode/限流。

不写 DB、不写缓存、不改 .env、不打印 token。
默认拒绝 live，必须 --confirm-live。最多 4 只股票 × 4 个日期，每次请求 sleep >= 2 秒。

用法：
  # official
  python scripts/diagnose_tushare_daily_basic_access.py \
      --source-mode official \
      --codes 000001,002142,002027,600519 \
      --dates 20260702,20260701,20250102,20240102 \
      --confirm-live --sleep-seconds 2

  # proxy（命令行临时 http-url，不写 .env）
  python scripts/diagnose_tushare_daily_basic_access.py \
      --source-mode proxy --http-url https://tu.brze.top \
      --codes 000001,002142,002027,600519 \
      --dates 20260702,20260701,20250102,20240102 \
      --confirm-live --sleep-seconds 2
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

OFFICIAL_ENDPOINT = "api.tushare.pro"
HTTP_PATH = "/api/pro"

FIELD_SETS: dict[str, list[str]] = {
    "minimal": ["ts_code", "trade_date"],
    "core": ["ts_code", "trade_date", "turnover_rate", "pe", "pb"],
    "full": [
        "ts_code", "trade_date", "close", "turnover_rate", "turnover_rate_f",
        "volume_ratio", "pe", "pe_ttm", "pb", "ps", "ps_ttm",
        "dv_ratio", "dv_ttm", "total_mv", "circ_mv",
    ],
}

STOCK_BASIC_FIELDS = ["ts_code", "symbol", "name", "area", "industry", "list_date"]
DAILY_FIELDS = ["ts_code", "trade_date", "close", "pct_chg"]

# 中文限流关键字（上一轮 unknown_error 的真正根因）
_RATE_LIMIT_KEYWORDS = (
    "rate limit", "too many requests", "server refused",
    "remaining", "exceeded", "frequency",
    "频率超限", "频次", "超限", "限流", "请求过于频繁",
)
_AUTH_ERROR_KEYWORDS = (
    "invalid token", "authentication failed", "invalid tenant key",
    "unauthorized", "token", "认证失败", "无效", "租户",
)
_PERMISSION_KEYWORDS = (
    "permission", "not authorized", "no permission", "not authorized to access",
    "权限", "无权", "未授权", "无法访问",
)
_INVALID_PARAMS_KEYWORDS = (
    "invalid params", "invalid field", "invalid api", "not supported",
    "参数", "字段", "不支持",
)


def _mask_token(tok: str) -> str:
    if not tok:
        return ""
    if len(tok) <= 6:
        return "***"
    return f"{tok[:3]}***{tok[-3:]}"


def _scrub_token(text: str, token: str) -> str:
    """脱敏：把原始 response 文本里出现的 token 替换为掩码。"""
    if not token or not text:
        return text
    try:
        return text.replace(token, _mask_token(token))
    except Exception:
        return text


def _classify_response(*, http_status: int, tushare_code: str | None, tushare_msg: str | None) -> str:
    """根据原始 HTTP status + Tushare code/msg 分类错误。

    分类优先级：network_error → auth_error → permission_error → rate_limited
              → invalid_params/field_error → empty_response → unknown
    """
    msg_lower = (tushare_msg or "").lower()
    msg_raw = tushare_msg or ""

    if http_status != 200:
        return "network_error" if http_status in (0, -1) else "http_error"

    # Tushare 业务码：0=成功，非 0=失败（参考官方文档）
    # 但空数据也可能是 code=0 rows=[]
    code_str = str(tushare_code) if tushare_code is not None else ""

    for kw in _AUTH_ERROR_KEYWORDS:
        if kw in msg_lower or kw in msg_raw:
            return "auth_error"
    for kw in _PERMISSION_KEYWORDS:
        if kw in msg_lower or kw in msg_raw:
            # daily_basic 权限不足常见 Tushare 文案：「抱歉，您没有访问该接口的权限」
            return "permission_error"
    for kw in _RATE_LIMIT_KEYWORDS:
        if kw in msg_lower or kw in msg_raw:
            return "rate_limited"
    for kw in _INVALID_PARAMS_KEYWORDS:
        if kw in msg_lower or kw in msg_raw:
            return "invalid_params"

    # Tushare 非零 code 且非上述分类 → 视为业务错误，落到 unknown
    if tushare_code is not None and str(tushare_code) not in ("0", "", "None"):
        return "unknown"

    return "empty_response"


def _resolve_endpoint(source_mode: str, http_url: str | None) -> str:
    if source_mode == "proxy":
        return (http_url or "").rstrip("/")
    return OFFICIAL_ENDPOINT


def _resolve_token() -> str:
    """从 .env / settings 读取 token（不打印）。"""
    from app.services.data_provider import tushare_safe_client
    tushare_safe_client.refresh_config()
    return tushare_safe_client._token or ""


def _resolve_env_http_url() -> str:
    """读取 .env 已配置的 TUSHARE_HTTP_URL（仅供 official/proxy 判断，不修改）。"""
    from app.services.data_provider import tushare_safe_client
    tushare_safe_client.refresh_config()
    return tushare_safe_client._http_url or ""


def _normalize_ts_code(code: str) -> str:
    code = code.strip()
    if "." in code:
        return code
    if code.startswith(("5", "6", "9")):
        return f"{code}.SH"
    return f"{code}.SZ"


def _call_tushare_http(
    *, endpoint: str, token: str, api_name: str, params: dict, fields: list[str], timeout: float = 30.0
) -> tuple[int, dict | None, str]:
    """直连 Tushare HTTP API，返回 (http_status, parsed_json, scrubbed_raw_text)。

    官方端点 POST https://api.tushare.pro/api/pro
    body = {"api_name":..., "token":..., "params":..., "fields":...}
    """
    import urllib.error
    import urllib.request

    scheme = "https" if endpoint.startswith("https://") or endpoint == OFFICIAL_ENDPOINT else (
        "http" if endpoint.startswith("http://") else "https"
    )
    if endpoint == OFFICIAL_ENDPOINT:
        url = f"https://{OFFICIAL_ENDPOINT}{HTTP_PATH}"
    elif endpoint.startswith(("http://", "https://")):
        base = endpoint.rstrip("/")
        # 代理通常也用 /api/pro 路径，但若已含路径则不再追加
        url = base if base.endswith(HTTP_PATH) else f"{base}{HTTP_PATH}"
    else:
        url = f"{scheme}://{endpoint}{HTTP_PATH}"

    body = json.dumps({
        "api_name": api_name,
        "token": token,
        "params": params,
        "fields": ",".join(fields),
    }).encode("utf-8")

    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.status
            raw_text = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raw_text = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
        return e.code, None, _scrub_token(raw_text, token)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return 0, None, f"network_error: {type(e).__name__}: {e}"

    scrubbed = _scrub_token(raw_text, token)
    try:
        parsed = json.loads(raw_text)
    except Exception:
        return status, None, scrubbed
    return status, parsed, scrubbed


def _extract_tushare_payload(parsed: dict | None) -> tuple[str | None, str | None, list[str], list[list[Any]]]:
    """从原始 JSON 取 code/msg/fields/items。"""
    if not isinstance(parsed, dict):
        return None, None, [], []
    code = parsed.get("code")
    msg = parsed.get("msg")
    data = parsed.get("data") or {}
    fields = list(data.get("fields") or [])
    items = list(data.get("items") or [])
    return code, msg, fields, items


def _row_to_dict(fields: list[str], row: list[Any]) -> dict:
    return {f: row[i] if i < len(row) else None for i, f in enumerate(fields)}


def _probe_api(
    *, endpoint: str, token: str, api_name: str, ts_code: str, trade_date: str,
    fields: list[str], field_set_label: str, sleep_seconds: float,
) -> dict:
    started = time.time()
    params = {"ts_code": ts_code, "trade_date": trade_date}
    http_status, parsed, raw_text = _call_tushare_http(
        endpoint=endpoint, token=token, api_name=api_name, params=params, fields=fields,
    )
    duration_ms = int((time.time() - started) * 1000)
    code, msg, resp_fields, items = _extract_tushare_payload(parsed)
    rows = len(items)
    error_type = _classify_response(http_status=http_status, tushare_code=code, tushare_msg=msg)

    values: dict[str, Any] = {
        "turnover_rate": None, "dv_ratio": None, "dv_ttm": None, "pe": None, "pb": None,
    }
    if rows > 0:
        first = _row_to_dict(resp_fields, items[0])
        for k in list(values.keys()):
            if k in first:
                v = first[k]
                try:
                    values[k] = float(v) if v is not None and v != "" else None
                except (TypeError, ValueError):
                    values[k] = None

    result = {
        "apiName": api_name,
        "tsCode": ts_code,
        "tradeDate": trade_date,
        "fieldSet": field_set_label,
        "httpStatus": http_status,
        "tushareCode": code,
        "tushareMsg": (msg or "")[:200] if msg else None,
        "rows": rows,
        "columns": resp_fields,
        "hasTurnoverRate": "turnover_rate" in resp_fields,
        "hasDvRatio": "dv_ratio" in resp_fields,
        "hasDvTtm": "dv_ttm" in resp_fields,
        "values": values,
        "durationMs": duration_ms,
        "errorType": error_type,
        "rawTextSnippet": (raw_text or "")[:300] if error_type not in ("empty_response",) else None,
    }
    time.sleep(max(0.1, sleep_seconds))
    return result


def _probe_symbol_date(
    *, endpoint: str, token: str, ts_code: str, trade_date: str, sleep_seconds: float,
) -> dict:
    """对单 code/date 依次测 stock_basic → daily → daily_basic(minimal/core/full)。"""
    out: dict[str, Any] = {
        "tsCode": ts_code,
        "tradeDate": trade_date,
        "stock_basic": _probe_api(
            endpoint=endpoint, token=token, api_name="stock_basic",
            ts_code=ts_code, trade_date=trade_date, fields=STOCK_BASIC_FIELDS,
            field_set_label="basic", sleep_seconds=sleep_seconds,
        ),
        "daily": _probe_api(
            endpoint=endpoint, token=token, api_name="daily",
            ts_code=ts_code, trade_date=trade_date, fields=DAILY_FIELDS,
            field_set_label="daily", sleep_seconds=sleep_seconds,
        ),
    }
    for label in ("minimal", "core", "full"):
        out[f"daily_basic_{label}"] = _probe_api(
            endpoint=endpoint, token=token, api_name="daily_basic",
            ts_code=ts_code, trade_date=trade_date, fields=FIELD_SETS[label],
            field_set_label=label, sleep_seconds=sleep_seconds,
        )
    out["conclusion"] = _conclude_symbol_date(out)
    return out


def _conclude_symbol_date(d: dict) -> str:
    sb = d.get("stock_basic", {})
    daily = d.get("daily", {})
    db_min = d.get("daily_basic_minimal", {})
    db_core = d.get("daily_basic_core", {})
    db_full = d.get("daily_basic_full", {})

    # 任一出现 auth/permission/rate_limited → 优先归类
    all_probes = [sb, daily, db_min, db_core, db_full]
    error_types = {p.get("errorType") for p in all_probes}
    if "auth_error" in error_types:
        return "auth_failed"
    if "permission_error" in error_types:
        return "daily_basic_permission_suspected" if "daily_basic" in str([p.get("apiName") for p in all_probes if p.get("errorType") == "permission_error"]) else "auth_failed"
    if "rate_limited" in error_types:
        return "rate_limited"
    if "network_error" in error_types or "http_error" in error_types:
        return "source_mode_failed"

    sb_rows = sb.get("rows", 0)
    daily_rows = daily.get("rows", 0)
    db_min_rows = db_min.get("rows", 0)
    db_core_rows = db_core.get("rows", 0)
    db_full_rows = db_full.get("rows", 0)

    if sb_rows == 0 and daily_rows == 0 and db_min_rows == 0:
        # 全无数据：symbol 无效或日期非交易日
        return "symbol_no_data" if sb_rows == 0 and daily_rows == 0 else "date_no_data"

    if daily_rows > 0 and db_min_rows == 0 and db_core_rows == 0 and db_full_rows == 0:
        # daily 有数据但 daily_basic 全空 → 权限/接口/日期（非交易日 daily_basic 不出）
        return "daily_basic_unavailable_or_permission_suspected"

    if db_min_rows > 0 and (db_core_rows == 0 or db_full_rows == 0):
        # minimal 有数据但 core/full 失败 → 字段问题
        return "field_set_failed"

    if db_min_rows > 0:
        return "api_available"

    return "unknown"


def _summarize_conclusions(results: list[dict]) -> dict[str, int]:
    summary: dict[str, int] = {}
    for r in results:
        c = r.get("conclusion", "unknown")
        summary[c] = summary.get(c, 0) + 1
    return summary


def _build_recommendation(*, official_summary: dict[str, int], proxy_summary: dict[str, int] | None) -> dict:
    """第五部分：是否建议配置代理。"""
    off_avail = official_summary.get("api_available", 0)
    off_perm = official_summary.get("daily_basic_unavailable_or_permission_suspected", 0)
    off_auth = official_summary.get("auth_failed", 0)
    off_rate = official_summary.get("rate_limited", 0)
    off_no_data = official_summary.get("date_no_data", 0) + official_summary.get("symbol_no_data", 0)

    proxy_avail = proxy_summary.get("api_available", 0) if proxy_summary else 0
    proxy_auth = proxy_summary.get("auth_failed", 0) if proxy_summary else 0
    proxy_perm = proxy_summary.get("daily_basic_unavailable_or_permission_suspected", 0) if proxy_summary else 0
    proxy_rate = proxy_summary.get("rate_limited", 0) if proxy_summary else 0

    rec: dict[str, Any] = {}

    if proxy_auth > 0 or proxy_perm > 0:
        rec["proxy"] = "not_recommended_proxy_auth_or_permission_error"
        rec["proxyReason"] = "proxy 报 invalid tenant key / auth / permission，不建议使用 proxy，需检查 proxy token/tenant"
    elif off_avail == 0 and proxy_avail > 0:
        rec["proxy"] = "recommended_use_tushare_http_url"
        rec["proxyReason"] = "official daily_basic rows=0 但 proxy rows>0；建议 TUSHARE_HTTP_URL=https://tu.brze.top，但代理无 SLA，需 circuit breaker；不要自动改 .env"
    elif off_avail > 0:
        rec["proxy"] = "not_needed_official_works"
        rec["proxyReason"] = "official daily_basic 可用，继续使用 official；下一步再 backfill dry-run"
    elif off_perm > 0 or off_auth > 0:
        rec["proxy"] = "not_recommended_check_token_permission"
        rec["proxyReason"] = "official/proxy 均 daily_basic 不可用，疑似 token 权限不足，建议检查 token daily_basic 接口权限"
    elif off_rate > 0:
        rec["proxy"] = "wait_and_retry"
        rec["proxyReason"] = "official 触发限流（频率超限），等待冷却后重试；不要继续请求"
    elif off_no_data > 0 and (proxy_summary is None or proxy_avail == 0):
        rec["proxy"] = "not_recommended_check_date_and_symbol"
        rec["proxyReason"] = "official/proxy 均 rows=0 且非权限/限流，检查日期是否交易日、symbol 是否有效"
    else:
        rec["proxy"] = "unknown"
        rec["proxyReason"] = "数据不足以判断"

    rec["recommendBackfillDryRun"] = (off_avail > 0) or (proxy_avail > 0 and off_avail == 0 and proxy_auth == 0)
    rec["recommendApply"] = False  # 本轮不 apply，dry-run 后人工再判断
    return rec


def _print_console_table(results: list[dict], source_mode: str, endpoint: str, token_masked: str) -> None:
    print("=" * 80)
    print(f"sourceMode={source_mode}  endpoint={endpoint}  tokenMasked={token_masked}")
    print("=" * 80)
    print("对照接口结果：")
    print(f"{'symbol':<8} | {'date':<10} | {'sb':>3} | {'daily':>5} | {'db_min':>6} | {'db_core':>7} | {'db_full':>7} | conclusion")
    print("-" * 80)
    for r in results:
        sym = r["tsCode"].split(".")[0]
        print(f"{sym:<8} | {r['tradeDate']:<10} | {r['stock_basic']['rows']:>3} | {r['daily']['rows']:>5} | "
              f"{r['daily_basic_minimal']['rows']:>6} | {r['daily_basic_core']['rows']:>7} | "
              f"{r['daily_basic_full']['rows']:>7} | {r['conclusion']}")

    print("-" * 80)
    print("daily_basic 字段结果：")
    print(f"{'symbol':<8} | {'usedDate':<10} | {'turnover_rate':>14} | {'dv_ratio':>10} | {'dv_ttm':>10} | {'pe':>8} | {'pb':>8} | errorType")
    print("-" * 80)
    for r in results:
        sym = r["tsCode"].split(".")[0]
        f = r["daily_basic_full"]
        v = f["values"]
        def _fmt(x):
            return "null" if x is None else f"{x:.4f}"
        print(f"{sym:<8} | {r['tradeDate']:<10} | {_fmt(v['turnover_rate']):>14} | "
              f"{_fmt(v['dv_ratio']):>10} | {_fmt(v['dv_ttm']):>10} | "
              f"{_fmt(v['pe']):>8} | {_fmt(v['pb']):>8} | {f['errorType']}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--codes", type=str, default="000001,002142,002027,600519")
    parser.add_argument("--dates", type=str, default="20260702,20260701,20250102,20240102")
    parser.add_argument("--max-codes", type=int, default=4)
    parser.add_argument("--max-dates", type=int, default=4)
    parser.add_argument("--confirm-live", action="store_true", default=False)
    parser.add_argument("--sleep-seconds", type=float, default=0.0)
    parser.add_argument("--source-mode", choices=["official", "proxy"], default="official")
    parser.add_argument("--http-url", type=str, default="", help="proxy 临时 http-url，不写入 .env")
    parser.add_argument("--ignore-env-http-url", action="store_true", default=False)
    parser.add_argument("--unsafe-rate-limit", action="store_true", default=False)
    parser.add_argument("--output-json", type=str, default="")
    args = parser.parse_args()

    if not args.confirm_live:
        print("FAIL: 必须 --confirm-live 才能请求 Tushare live（默认拒绝）")
        return 1

    codes = [s.strip() for s in args.codes.split(",") if s.strip()][: args.max_codes]
    dates = [s.strip().replace("-", "") for s in args.dates.split(",") if s.strip()][: args.max_dates]
    if not codes or not dates:
        print("FAIL: codes/dates 为空")
        return 1

    # 确定 endpoint & token（不修改 .env）
    env_http_url = _resolve_env_http_url()
    token = _resolve_token()
    token_exists = bool(token)
    token_length = len(token)
    token_masked = _mask_token(token)

    if args.source_mode == "proxy":
        http_url = args.http_url or ("" if args.ignore_env_http_url else env_http_url)
        if not http_url:
            print("FAIL: proxy 模式但 --http-url 为空且 .env 未配置 TUSHARE_HTTP_URL → CONFIG_ERROR")
            return 1
        endpoint = _resolve_endpoint("proxy", http_url)
        source_mode = "proxy"
        http_url_from = "cli" if args.http_url else "env"
    else:
        endpoint = OFFICIAL_ENDPOINT
        source_mode = "official"
        http_url_from = "default"

    # 频率策略：official daily_basic 默认 65s（free tier 1次/分钟）
    if args.sleep_seconds <= 0:
        args.sleep_seconds = 65.0 if source_mode == "official" else 2.0
    effective_sleep = args.sleep_seconds
    if source_mode == "official" and effective_sleep < 65 and not args.unsafe_rate_limit:
        print(f"WARN: official daily_basic free tier = 1次/分钟，--sleep-seconds={effective_sleep} < 65，自动提升到 65")
        effective_sleep = 65.0
    if effective_sleep < 2:
        print(f"WARN: --sleep-seconds={effective_sleep} < 2，自动调到 2（保护限流）")
        effective_sleep = 2.0

    # circuit key（按 sourceMode+endpoint 隔离）
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from app.services.data_provider.proxy_circuit_breaker import build_circuit_key, snapshot as cb_snap
    circuit_key_db = build_circuit_key(source_mode, endpoint, "daily_basic")
    circuit_snapshot_db = cb_snap(key=circuit_key_db)

    # 断言不修改 .env（本轮硬性约束）
    env_path = Path(__file__).resolve().parents[1] / ".env"
    env_mtime_before = env_path.stat().st_mtime if env_path.exists() else 0

    print("=" * 80)
    print("Tushare daily_basic 接入诊断（只读，raw HTTP，绕过 SDK）")
    print("=" * 80)
    print(f"sourceMode: {source_mode}")
    print(f"endpoint: {endpoint}")
    print(f"httpUrlFrom: {http_url_from}")
    print(f"envTushareHttpUrlConfigured: {bool(env_http_url)}")
    print(f"tokenExists: {token_exists}")
    print(f"tokenLength: {token_length}")
    print(f"tokenMasked: {token_masked}")
    print(f"circuitKey: {circuit_key_db}")
    print(f"circuitStatus: {circuit_snapshot_db.get('status')}")
    print(f"effectiveSleepSeconds: {effective_sleep}")
    print(f"codes: {codes}")
    print(f"dates: {dates}")

    if not token_exists:
        print("FAIL: token 缺失（config_error），终止")
        return 1

    results: list[dict] = []
    rate_limited_seen = False
    for code in codes:
        if rate_limited_seen:
            print(f"WARN: 已触发 rate_limited，跳过剩余 {code}")
            break
        ts_code = _normalize_ts_code(code)
        for d in dates:
            if rate_limited_seen:
                break
            print(f"--- probing {ts_code} @ {d} ---")
            r = _probe_symbol_date(
                endpoint=endpoint, token=token, ts_code=ts_code, trade_date=d,
                sleep_seconds=effective_sleep,
            )
            results.append(r)
            if r.get("conclusion") == "rate_limited":
                rate_limited_seen = True
                print(f"WARN: {ts_code}@{d} 触发 rate_limited，停止后续请求")

    # 汇总
    conclusion_summary = _summarize_conclusions(results)
    _print_console_table(results, source_mode, endpoint, token_masked)
    print("-" * 80)
    print(f"conclusionSummary: {conclusion_summary}")

    # 输出 JSON（不含 token）
    if args.output_json:
        out_path = args.output_json
    else:
        out_dir = os.path.join(os.path.dirname(__file__), "..", "backups")
        os.makedirs(out_dir, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        tag = "official" if source_mode == "official" else "proxy"
        out_path = os.path.join(out_dir, f"tushare_daily_basic_access_{tag}_{stamp}.json")

    payload = {
        "diagnosed_at": datetime.now().isoformat(timespec="seconds"),
        "sourceMode": source_mode,
        "endpoint": endpoint,
        "httpUrlFrom": http_url_from,
        "envTushareHttpUrlConfigured": bool(env_http_url),
        "tokenExists": token_exists,
        "tokenLength": token_length,
        "tokenMasked": token_masked,
        "circuitKey": circuit_key_db,
        "circuitStatus": circuit_snapshot_db.get("status"),
        "effectiveSleepSeconds": effective_sleep,
        "codes": codes,
        "dates": dates,
        "fieldSets": {k: v for k, v in FIELD_SETS.items()},
        "results": results,
        "conclusionSummary": conclusion_summary,
        "envFileModified": (env_path.stat().st_mtime if env_path.exists() else 0) != env_mtime_before,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"输出 JSON: {out_path}")

    if payload["envFileModified"]:
        print("FAIL: .env 被修改（本轮禁止）")
        return 1

    # 验证 token 未泄露到输出
    if token and token in json.dumps(payload, ensure_ascii=False):
        print("FAIL: token 明文出现在输出 JSON（本轮禁止）")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
