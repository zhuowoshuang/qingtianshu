"""Tushare daily_basic 字段探测脚本（只读，不写 DB/缓存，不打印 token）。

用法：
  python scripts/probe_tushare_daily_basic_fields.py --codes 000001,002142,002027 --date 20260702 --confirm-live --max-codes 3
  python scripts/probe_tushare_daily_basic_fields.py --codes 000001 --confirm-live --date-fallback-days 5

默认拒绝 live，必须 --confirm-live。最多 3 只股票，每只每个日期最多一次请求，sleep >= 2 秒。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

FIELDS_REQUIRED = (
    "ts_code,trade_date,close,turnover_rate,turnover_rate_f,volume_ratio,"
    "pe,pe_ttm,pb,ps,ps_ttm,dv_ratio,dv_ttm,total_mv,circ_mv"
)


def _mask_token(tok: str) -> str:
    if not tok:
        return ""
    if len(tok) <= 6:
        return "***"
    return f"{tok[:3]}***{tok[-3:]}"


def _classify_error(error: str, *, token_exists: bool) -> str:
    """根据 Tushare 抛出的异常文本分类错误。

    上一轮根因：18 次 rows=0 被标 unknown_error，实际文案是中文限流
    「抱歉，您访问接口(daily_basic)频率超限(1次/分钟)」。本轮补齐中英文关键字，
    并把 rows=0 且无异常文案的情形单独由 _probe_one 标 empty_response。
    """
    lowered = (error or "").lower()
    raw = error or ""
    if not token_exists:
        return "config_error"
    if "invalid token" in lowered or "authentication" in lowered or "invalid tenant" in lowered:
        return "auth_error"
    if "permission" in lowered or "no permission" in lowered or "not authorized" in lowered or "40001" in lowered \
        or "权限" in raw or "无权" in raw or "未授权" in raw:
        return "permission_error"
    if ("rate limit" in lowered or "too many" in lowered or "server refused" in lowered
            or "remaining" in lowered or "exceeded" in lowered or "frequency" in lowered
            or "频率超限" in raw or "频次" in raw or "超限" in raw or "限流" in raw or "请求过于频繁" in raw):
        return "rate_limited"
    if "timeout" in lowered:
        return "timeout"
    if "ssl" in lowered or "eof" in lowered or "connection" in lowered:
        return "network_error"
    # 不再把带异常文案但未命中分类的 rows=0 直接归 unknown_error：
    # Tushare 抛异常且文案未识别 → invalid_params（字段/参数问题更可能），
    # 真正的「rows=0 且无异常」由 _probe_one 显式标 empty_response。
    return "invalid_params"


def _probe_daily_rows(pro, ts_code: str, trade_date: str) -> tuple[int, str | None]:
    """对照接口：同 code/date 调用 daily，返回 (rows, errorType)。

    用于区分「daily_basic 空」是 daily_basic 接口/权限问题还是日期/样本无数据：
    daily 有数据但 daily_basic 空 → daily_basic_unavailable_or_permission_suspected。
    本函数失败时不抛异常，仅返回 (0, errorType)。
    """
    try:
        data = pro.daily(ts_code=ts_code, trade_date=trade_date, fields="ts_code,trade_date,close,pct_chg")
        if data is None or getattr(data, "empty", False):
            return 0, "empty_response"
        return len(data), None
    except Exception as exc:
        return 0, _classify_error(str(exc), token_exists=True)


def _probe_one(pro, ts_code: str, trade_date: str, daily_rows: int | None = None) -> dict:
    """单只股票单日探测。

    daily_rows: 可选，同 code/date 的 daily 接口行数。传入后会用于细化 rows=0 分类：
    daily_rows>0 但 daily_basic rows=0 → daily_basic_unavailable_or_permission_suspected。
    """
    started = time.time()
    result: dict = {
        "symbol": ts_code.split(".")[0],
        "ts_code": ts_code,
        "requestedDate": trade_date,
        "usedDate": trade_date,
        "rows": 0,
        "columns": [],
        "hasTurnoverRateColumn": False,
        "hasDvRatioColumn": False,
        "hasDvTtmColumn": False,
        "turnoverRate": None,
        "dvRatio": None,
        "dvTtm": None,
        "pe": None,
        "pb": None,
        "durationMs": 0,
        "errorType": None,
        "error": None,
        "dailyRows": daily_rows,
    }
    try:
        data = pro.daily_basic(ts_code=ts_code, trade_date=trade_date, fields=FIELDS_REQUIRED)
        result["durationMs"] = int((time.time() - started) * 1000)
        if data is None or getattr(data, "empty", False):
            # rows=0 且无 API 异常：标 empty_response；
            # 若 daily 有数据则升级为 daily_basic_unavailable_or_permission_suspected。
            if daily_rows is not None and daily_rows > 0:
                result["errorType"] = "daily_basic_unavailable_or_permission_suspected"
                result["error"] = f"daily rows={daily_rows} but daily_basic rows=0"
            else:
                result["errorType"] = "empty_response"
                result["error"] = "rows=0"
            return result
        cols = list(data.columns)
        result["columns"] = cols
        result["rows"] = len(data)
        result["hasTurnoverRateColumn"] = "turnover_rate" in cols
        result["hasDvRatioColumn"] = "dv_ratio" in cols
        result["hasDvTtmColumn"] = "dv_ttm" in cols
        # 取第一行（按 trade_date 排序后最新）
        df = data.sort_values("trade_date", ascending=False)
        row = df.iloc[0]
        result["usedDate"] = str(row.get("trade_date", trade_date))
        if result["hasTurnoverRateColumn"]:
            v = row.get("turnover_rate")
            result["turnoverRate"] = float(v) if v is not None and str(v) != "nan" else None
        if result["hasDvRatioColumn"]:
            v = row.get("dv_ratio")
            result["dvRatio"] = float(v) if v is not None and str(v) != "nan" else None
        if result["hasDvTtmColumn"]:
            v = row.get("dv_ttm")
            result["dvTtm"] = float(v) if v is not None and str(v) != "nan" else None
        v = row.get("pe")
        result["pe"] = float(v) if v is not None and str(v) != "nan" else None
        v = row.get("pb")
        result["pb"] = float(v) if v is not None and str(v) != "nan" else None
        # 字段缺失分类
        if not (result["hasTurnoverRateColumn"] and result["hasDvRatioColumn"] and result["hasDvTtmColumn"]):
            result["errorType"] = "field_missing"
        elif result["turnoverRate"] is None and result["dvRatio"] is None and result["dvTtm"] is None:
            result["errorType"] = "value_missing"
        return result
    except Exception as exc:
        result["durationMs"] = int((time.time() - started) * 1000)
        result["error"] = str(exc)[:200]
        result["errorType"] = _classify_error(str(exc), token_exists=True)
        return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--codes", type=str, default="000001,002142,002027")
    parser.add_argument("--date", type=str, default="", help="YYYYMMDD，默认 latest daily_prices")
    parser.add_argument("--date-fallback-days", type=int, default=5)
    parser.add_argument("--confirm-live", action="store_true", default=False)
    parser.add_argument("--max-codes", type=int, default=3)
    parser.add_argument("--sleep-seconds", type=float, default=0.0)
    parser.add_argument("--ignore-circuit", action="store_true", default=False)
    parser.add_argument("--output-json", type=str, default="")
    parser.add_argument("--skip-daily-cross-check", action="store_true", default=False,
                        help="跳过 daily 对照接口（减少请求数，但失去权限/日期区分能力）")
    parser.add_argument("--source-mode", choices=["official", "proxy"], default="official")
    parser.add_argument("--http-url", type=str, default="", help="proxy 临时 http-url，不写入 .env")
    parser.add_argument("--ignore-env-http-url", action="store_true", default=False)
    parser.add_argument("--unsafe-rate-limit", action="store_true", default=False)
    args = parser.parse_args()

    if not args.confirm_live:
        print("FAIL: 必须 --confirm-live 才能请求 Tushare live（默认拒绝，保护限流）")
        return 1

    codes = [s.strip() for s in args.codes.split(",") if s.strip()][: args.max_codes]
    if len(codes) > args.max_codes:
        codes = codes[: args.max_codes]

    # sourceMode / endpoint 解析（不写 .env）
    from app.services.data_provider import tushare_safe_client
    tushare_safe_client.refresh_config()
    token = tushare_safe_client._token
    source_mode, endpoint, http_url_from = tushare_safe_client.resolve_source_mode(
        cli_source_mode=args.source_mode, cli_http_url=args.http_url or None,
        ignore_env_http_url=args.ignore_env_http_url,
    )
    if source_mode == "proxy" and not endpoint:
        print("FAIL: --source-mode proxy 但无 --http-url 且 .env 未配置 TUSHARE_HTTP_URL → CONFIG_ERROR")
        return 1
    http_url_override = endpoint if source_mode == "proxy" else ""

    # 频率策略：official daily_basic 默认 65s
    if args.sleep_seconds <= 0:
        args.sleep_seconds = 65.0 if source_mode == "official" else 2.0
    effective_sleep = args.sleep_seconds
    if source_mode == "official" and effective_sleep < 65 and not args.unsafe_rate_limit:
        print(f"WARN: official daily_basic free tier = 1次/分钟，--sleep-seconds={effective_sleep} < 65，自动提升到 65")
        effective_sleep = 65.0

    token_exists = bool(token)
    token_length = len(token)
    token_masked = _mask_token(token)

    # circuit 状态（按 sourceMode+endpoint+daily_basic 隔离）
    from app.services.data_provider import proxy_circuit_breaker
    circuit_key = proxy_circuit_breaker.build_circuit_key(source_mode, endpoint, "daily_basic")
    circuit = proxy_circuit_breaker.snapshot(key=circuit_key)
    circuit_status = circuit.get("status", "unknown")

    print("=" * 60)
    print("Tushare daily_basic 字段探测（只读）")
    print("=" * 60)
    print(f"sourceMode: {source_mode}")
    print(f"endpoint: {endpoint}")
    print(f"httpUrlFrom: {http_url_from}")
    print(f"tokenExists: {token_exists}")
    print(f"tokenLength: {token_length}")
    print(f"tokenMasked: {token_masked}")
    print(f"circuitKey: {circuit_key}")
    print(f"circuitStatus: {circuit_status}")
    print(f"effectiveSleepSeconds: {effective_sleep}")
    print(f"codes: {codes}")
    print(f"ignoreCircuit: {args.ignore_circuit}")

    if not token_exists:
        print("FAIL: token 缺失（config_error），终止")
        return 1

    # circuit 检查（仅检查当前 sourceMode 的 circuit）
    if not args.ignore_circuit and not proxy_circuit_breaker.allow_request(key=circuit_key):
        print(f"FAIL: circuit open for {circuit_key}（冷却中），终止。coolDownUntil={circuit.get('coolDownUntil')}")
        return 1

    # 确定 date
    import sqlite3
    DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")
    if not args.date:
        c = sqlite3.connect(DB_PATH)
        latest = c.execute("SELECT MAX(trade_date) AS d FROM daily_prices").fetchone()[0]
        c.close()
        trade_date = str(latest).replace("-", "") if latest else datetime.now().strftime("%Y%m%d")
    else:
        trade_date = args.date.replace("-", "")

    # 生成 fallback 日期列表
    fallback_dates = [trade_date]
    try:
        base = datetime.strptime(trade_date, "%Y%m%d")
        for i in range(1, args.date_fallback_days + 1):
            fallback_dates.append((base - timedelta(days=i)).strftime("%Y%m%d"))
    except ValueError:
        pass

    print(f"requestedDate: {trade_date}  fallbackDates: {fallback_dates}")

    # 初始化 pro client（用 http_url_override，不改 .env）
    pro = tushare_safe_client._get_pro(http_url_override=http_url_override)
    if pro is None:
        print("FAIL: Tushare client 初始化失败（config_error/auth_error）")
        return 1

    results = []
    from app.services.data_provider.tushare_provider import normalize_ts_code

    daily_cross_check = not args.skip_daily_cross_check
    for code in codes:
        ts_code = normalize_ts_code(code)
        probed = False
        for d in fallback_dates:
            print(f"--- probing {ts_code} @ {d} ---")
            daily_rows: int | None = None
            if daily_cross_check:
                daily_rows, daily_err = _probe_daily_rows(pro, ts_code, d)
                time.sleep(effective_sleep)
                if daily_err in ("rate_limited", "auth_error", "permission_error"):
                    print(f"  daily 对照触发 {daily_err}，跳过剩余 fallback")
                    # 仍跑一次 daily_basic 以记录该 code/date
            r = _probe_one(pro, ts_code, d, daily_rows=daily_rows)
            results.append(r)
            time.sleep(effective_sleep)
            if r["rows"] > 0:
                probed = True
                break  # 拿到数据，不再 fallback
        if not probed:
            print(f"  {code}: 所有 fallback 日期均 rows=0")

    # 输出汇总
    print("=" * 60)
    print("探测汇总")
    print("=" * 60)
    has_tr = sum(1 for r in results if r["turnoverRate"] is not None)
    has_dv = sum(1 for r in results if r["dvRatio"] is not None or r["dvTtm"] is not None)
    print(f"totalProbes: {len(results)}")
    print(f"turnoverRateFound: {has_tr}")
    print(f"dvRatioOrDvTtmFound: {has_dv}")
    print(f"errorTypes: {sorted(set(r['errorType'] for r in results if r['errorType']))}")
    for r in results:
        print(f"  {r['symbol']} @ {r['usedDate']}: rows={r['rows']} tr={r['turnoverRate']} dv_ratio={r['dvRatio']} dv_ttm={r['dvTtm']} pe={r['pe']} pb={r['pb']} errorType={r['errorType']}")

    # 写 JSON（不写 token）
    if args.output_json:
        out_path = args.output_json
    else:
        out_dir = os.path.join(os.path.dirname(__file__), "..", "backups")
        os.makedirs(out_dir, exist_ok=True)
        out_path = os.path.join(out_dir, f"tushare_daily_basic_probe_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
    payload = {
        "probed_at": datetime.now().isoformat(timespec="seconds"),
        "sourceMode": source_mode,
        "endpoint": endpoint,
        "httpUrlFrom": http_url_from,
        "tokenExists": token_exists,
        "tokenLength": token_length,
        "tokenMasked": token_masked,
        "circuitKey": circuit_key,
        "circuitStatus": circuit_status,
        "effectiveSleepSeconds": effective_sleep,
        "requestedDate": trade_date,
        "fallbackDates": fallback_dates,
        "results": results,
        "summary": {
            "totalProbes": len(results),
            "turnoverRateFound": has_tr,
            "dvRatioOrDvTtmFound": has_dv,
            "errorTypes": sorted(set(r["errorType"] for r in results if r["errorType"])),
        },
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"输出 JSON: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
