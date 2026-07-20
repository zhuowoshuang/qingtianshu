"""proxy daily_basic 小范围安全诊断（只读，不写 DB/缓存/.env）。

只做 proxy daily_basic 小样本诊断：
1. 读取 token（不打印）
2. 使用 --http-url 或 env TUSHARE_HTTP_URL
3. 检查 proxy circuit key（official 的 open 不阻止本脚本）
4. stock_basic 对照 → daily 对照 → daily_basic minimal/core/full
5. 汇总 turnover_rate>0 / dv_ratio>0 / dv_ttm>0
6. 输出是否建议进入 backfill dry-run（不执行 backfill，不 apply）

用法：
  python scripts/run_tushare_proxy_daily_basic_probe_safe.py \
      --http-url https://tu.brze.top --codes 000001,002142,002027 \
      --dates 20250102,20240102 --max-codes 3 --confirm-live --sleep-seconds 2
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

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
    "full": ["ts_code", "trade_date", "turnover_rate", "dv_ratio", "dv_ttm", "pe", "pb", "total_mv", "circ_mv"],
}
STOCK_BASIC_FIELDS = ["ts_code", "symbol", "name", "area", "industry", "list_date"]
DAILY_FIELDS = ["ts_code", "trade_date", "close", "pct_chg"]

_RATE_LIMIT_KEYWORDS = (
    "rate limit", "too many requests", "frequency", "exceeded",
    "频率超限", "频次", "超限", "限流", "请求过于频繁",
)
_AUTH_KEYWORDS = ("invalid token", "authentication failed", "invalid tenant key", "认证失败", "无效", "租户")
_PERM_KEYWORDS = ("permission", "not authorized", "权限", "无权", "未授权")


def _mask_token(tok: str) -> str:
    if not tok:
        return ""
    if len(tok) <= 6:
        return "***"
    return f"{tok[:3]}***{tok[-3:]}"


def _scrub(text: str, token: str) -> str:
    if not token or not text:
        return text
    try:
        return text.replace(token, _mask_token(token))
    except Exception:
        return text


def _classify(http_status: int, code, msg: str | None, source_mode: str) -> str:
    msg_lower = (msg or "").lower()
    msg_raw = msg or ""
    if http_status != 200:
        return "network_error" if http_status in (0, -1) else "http_error"
    for kw in _AUTH_KEYWORDS:
        if kw in msg_lower or kw in msg_raw:
            return "proxy_auth_error" if source_mode == "proxy" else "auth_error"
    for kw in _PERM_KEYWORDS:
        if kw in msg_lower or kw in msg_raw:
            return "permission_error"
    for kw in _RATE_LIMIT_KEYWORDS:
        if kw in msg_lower or kw in msg_raw:
            return "rate_limited"
    if code is not None and str(code) not in ("0", "", "None"):
        return "unknown"
    return "empty_response"


def _normalize_ts_code(code: str) -> str:
    code = code.strip()
    if "." in code:
        return code
    if code.startswith(("5", "6", "9")):
        return f"{code}.SH"
    return f"{code}.SZ"


def _call_http(endpoint: str, token: str, api_name: str, params: dict, fields: list[str], timeout: float = 30.0):
    import urllib.error
    import urllib.request
    if endpoint.startswith(("http://", "https://")):
        base = endpoint.rstrip("/")
        url = base if base.endswith(HTTP_PATH) else f"{base}{HTTP_PATH}"
    else:
        url = f"https://{endpoint}{HTTP_PATH}"
    body = json.dumps({"api_name": api_name, "token": token, "params": params,
                       "fields": ",".join(fields)}).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.status
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else str(e)
        return e.code, None, _scrub(raw, token)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return 0, None, f"network_error: {type(e).__name__}: {e}"
    scrubbed = _scrub(raw, token)
    try:
        return status, json.loads(raw), scrubbed
    except Exception:
        return status, None, scrubbed


def _extract(parsed):
    if not isinstance(parsed, dict):
        return None, None, [], []
    data = parsed.get("data") or {}
    return parsed.get("code"), parsed.get("msg"), list(data.get("fields") or []), list(data.get("items") or [])


def _probe(endpoint, token, source_mode, api_name, ts_code, trade_date, fields, label, sleep_s):
    started = time.time()
    params = {"ts_code": ts_code, "trade_date": trade_date}
    status, parsed, raw = _call_http(endpoint, token, api_name, params, fields)
    dur = int((time.time() - started) * 1000)
    code, msg, resp_fields, items = _extract(parsed)
    rows = len(items)
    err = _classify(status, code, msg, source_mode)
    vals = {"turnover_rate": None, "dv_ratio": None, "dv_ttm": None, "pe": None, "pb": None}
    if rows > 0:
        first = {f: (items[0][i] if i < len(items[0]) else None) for i, f in enumerate(resp_fields)}
        for k in vals:
            if k in first:
                v = first[k]
                try:
                    vals[k] = float(v) if v is not None and v != "" else None
                except (TypeError, ValueError):
                    vals[k] = None
    time.sleep(max(0.1, sleep_s))
    return {"apiName": api_name, "tsCode": ts_code, "tradeDate": trade_date, "fieldSet": label,
            "httpStatus": status, "tushareCode": code, "tushareMsg": (msg or "")[:200] if msg else None,
            "rows": rows, "columns": resp_fields, "values": vals, "durationMs": dur,
            "errorType": err, "rawSnippet": (raw or "")[:200] if err != "empty_response" else None}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--http-url", type=str, default="")
    parser.add_argument("--codes", type=str, default="000001,002142,002027")
    parser.add_argument("--dates", type=str, default="20250102,20240102")
    parser.add_argument("--max-codes", type=int, default=3)
    parser.add_argument("--max-dates", type=int, default=2)
    parser.add_argument("--confirm-live", action="store_true", default=False)
    parser.add_argument("--sleep-seconds", type=float, default=2.0)
    parser.add_argument("--output-json", type=str, default="")
    args = parser.parse_args()

    if not args.confirm_live:
        print("FAIL: 必须 --confirm-live 才能请求 proxy live（默认拒绝）")
        return 1

    codes = [s.strip() for s in args.codes.split(",") if s.strip()][: args.max_codes]
    dates = [s.strip().replace("-", "") for s in args.dates.split(",") if s.strip()][: args.max_dates]
    if not codes or not dates:
        print("FAIL: codes/dates 为空")
        return 1
    if args.sleep_seconds < 2:
        print(f"WARN: --sleep-seconds={args.sleep_seconds} < 2，自动调到 2")
        args.sleep_seconds = 2.0

    from app.services.data_provider import tushare_safe_client
    tushare_safe_client.refresh_config()
    token = tushare_safe_client._token
    env_http_url = tushare_safe_client._http_url
    token_exists = bool(token)
    token_masked = _mask_token(token)

    # proxy endpoint 解析（命令行优先，不写 .env）
    http_url = args.http_url or env_http_url
    http_url_from = "cli" if args.http_url else ("env" if env_http_url else "missing")
    if not http_url:
        result = {"overall": "CONFIG_ERROR", "sourceMode": "proxy", "endpoint": "",
                  "tokenExists": token_exists, "tokenMasked": token_masked,
                  "circuitKey": "", "doNotApplyReason": "proxy 模式但无 --http-url 且 .env 未配置 TUSHARE_HTTP_URL"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    endpoint = http_url.rstrip("/")
    if not endpoint.startswith(("http://", "https://")):
        endpoint = f"https://{endpoint}"
    source_mode = "proxy"

    # proxy circuit key（按 proxy:endpoint:daily_basic 隔离）
    from app.services.data_provider.proxy_circuit_breaker import build_circuit_key, snapshot as cb_snap, allow_request
    circuit_key = build_circuit_key(source_mode, endpoint, "daily_basic")
    circuit = cb_snap(key=circuit_key)

    # .env mtime 校验
    env_path = Path(__file__).resolve().parents[1] / ".env"
    env_mtime_before = env_path.stat().st_mtime if env_path.exists() else 0

    print("=" * 80)
    print("proxy daily_basic 安全诊断（只读，不写 DB/.env）")
    print("=" * 80)
    print(f"sourceMode: {source_mode}")
    print(f"endpoint: {endpoint}")
    print(f"httpUrlFrom: {http_url_from}")
    print(f"tokenExists: {token_exists}")
    print(f"tokenMasked: {token_masked}")
    print(f"circuitKey: {circuit_key}")
    print(f"circuitStatus: {circuit.get('status')}")
    print(f"codes: {codes}  dates: {dates}  sleepSeconds: {args.sleep_seconds}")

    if not token_exists:
        result = {"overall": "CONFIG_ERROR", "sourceMode": source_mode, "endpoint": endpoint,
                  "tokenExists": False, "tokenMasked": "", "circuitKey": circuit_key,
                  "doNotApplyReason": "token 缺失"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    if circuit.get("status") == "open":
        result = {"overall": "PROXY_RATE_LIMITED", "sourceMode": source_mode, "endpoint": endpoint,
                  "tokenExists": True, "tokenMasked": token_masked, "circuitKey": circuit_key,
                  "circuitStatus": "open", "coolDownUntil": circuit.get("coolDownUntil"),
                  "doNotApplyReason": "proxy circuit open，停止"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    results: list[dict] = []
    stop = False
    for code in codes:
        if stop:
            break
        ts_code = _normalize_ts_code(code)
        for d in dates:
            if stop:
                break
            print(f"--- proxy probing {ts_code} @ {d} ---")
            r = {
                "tsCode": ts_code, "tradeDate": d,
                "stock_basic": _probe(endpoint, token, source_mode, "stock_basic", ts_code, d,
                                      STOCK_BASIC_FIELDS, "basic", args.sleep_seconds),
                "daily": _probe(endpoint, token, source_mode, "daily", ts_code, d,
                                DAILY_FIELDS, "daily", args.sleep_seconds),
            }
            for label in ("minimal", "core", "full"):
                r[f"daily_basic_{label}"] = _probe(endpoint, token, source_mode, "daily_basic", ts_code, d,
                                                    FIELD_SETS[label], label, args.sleep_seconds)
            results.append(r)
            # 触发 proxy_auth_error / rate_limited 立即停止
            ets = {v.get("errorType") for v in r.values() if isinstance(v, dict)}
            if "proxy_auth_error" in ets or "rate_limited" in ets:
                print(f"WARN: 触发 {ets}，停止后续请求")
                stop = True

    # 汇总
    stock_basic_ok = any(r["stock_basic"]["rows"] > 0 for r in results)
    daily_ok = any(r["daily"]["rows"] > 0 for r in results)
    daily_basic_ok = any(r[f"daily_basic_{l}"]["rows"] > 0 for r in results for l in ("minimal", "core", "full"))
    tr_found = sum(1 for r in results for l in ("minimal", "core", "full")
                   if r[f"daily_basic_{l}"]["values"]["turnover_rate"] is not None
                   and r[f"daily_basic_{l}"]["values"]["turnover_rate"] > 0)
    dv_ratio_found = sum(1 for r in results for l in ("minimal", "core", "full")
                         if r[f"daily_basic_{l}"]["values"]["dv_ratio"] is not None
                         and r[f"daily_basic_{l}"]["values"]["dv_ratio"] > 0)
    dv_ttm_found = sum(1 for r in results for l in ("minimal", "core", "full")
                       if r[f"daily_basic_{l}"]["values"]["dv_ttm"] is not None
                       and r[f"daily_basic_{l}"]["values"]["dv_ttm"] > 0)

    # overall 判定
    all_errs = {v.get("errorType") for r in results for v in r.values() if isinstance(v, dict)}
    # 接口全部 http_error/network_error → proxy 端点本身不可达，source_mode_failed
    endpoint_unreachable = bool(all_errs) and all_errs.issubset({"http_error", "network_error"})
    if "proxy_auth_error" in all_errs:
        overall = "PROXY_AUTH_ERROR"
        do_not = "proxy invalid tenant key / auth error，不建议使用 proxy，需检查 proxy token/tenant"
    elif "rate_limited" in all_errs:
        overall = "PROXY_RATE_LIMITED"
        do_not = "proxy 限流，停止请求"
    elif endpoint_unreachable:
        overall = "PROXY_SOURCE_MODE_FAILED"
        do_not = "proxy 端点返回 HTTP 404/网络错误，端点路径不存在或服务下线，不建议使用 proxy"
    elif not daily_basic_ok and daily_ok:
        overall = "PROXY_EMPTY_RESPONSE"
        do_not = "daily 有数据但 daily_basic 空 → daily_basic_unavailable_or_permission_suspected，不建议 backfill"
    elif daily_basic_ok and (tr_found == 0 and dv_ratio_found == 0 and dv_ttm_found == 0):
        overall = "PROXY_FIELD_MISSING"
        do_not = "daily_basic rows>0 但 turnover_rate/dv_ratio/dv_ttm 全空 → value_missing，不建议 apply"
    elif daily_basic_ok and (tr_found > 0 or dv_ratio_found > 0 or dv_ttm_found > 0):
        overall = "PROXY_DAILY_BASIC_AVAILABLE"
        do_not = "可进入 backfill dry-run（仍不 apply）"
    else:
        overall = "PROXY_EMPTY_RESPONSE"
        do_not = "daily_basic 全 rows=0，不建议 backfill dry-run"

    rec = ""
    if overall == "PROXY_DAILY_BASIC_AVAILABLE":
        rec = f"python scripts/backfill_strategy_pool_market_fields.py --dry-run --source-mode proxy --http-url {http_url} --codes {','.join(codes)} --fields turnover_rate,dividend_yield --refresh-live --confirm-live"
    else:
        rec = "不建议继续 backfill dry-run"

    result = {
        "overall": overall,
        "sourceMode": source_mode,
        "endpoint": endpoint,
        "httpUrlFrom": http_url_from,
        "tokenExists": True,
        "tokenMasked": token_masked,
        "circuitKey": circuit_key,
        "circuitStatus": circuit.get("status"),
        "stockBasicOk": stock_basic_ok,
        "dailyOk": daily_ok,
        "dailyBasicOk": daily_basic_ok,
        "turnoverRateFound": tr_found,
        "dvRatioFound": dv_ratio_found,
        "dvTtmFound": dv_ttm_found,
        "recommendedNextCommand": rec,
        "doNotApplyReason": do_not if overall != "PROXY_DAILY_BASIC_AVAILABLE" else "本轮不 apply，dry-run 后人工判断",
        "results": results,
    }

    # 写 JSON（不含 token）
    if args.output_json:
        out_path = args.output_json
    else:
        out_dir = os.path.join(os.path.dirname(__file__), "..", "backups")
        os.makedirs(out_dir, exist_ok=True)
        out_path = os.path.join(out_dir, f"tushare_proxy_daily_basic_probe_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")

    env_modified = (env_path.stat().st_mtime if env_path.exists() else 0) != env_mtime_before
    result["envFileModified"] = env_modified
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print("=" * 80)
    print(json.dumps({k: v for k, v in result.items() if k != "results"}, ensure_ascii=False, indent=2))
    print(f"输出 JSON: {out_path}")

    if env_modified:
        print("FAIL: .env 被修改（本轮禁止）")
        return 1
    if token and token in json.dumps(result, ensure_ascii=False):
        print("FAIL: token 明文出现在输出（本轮禁止）")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
