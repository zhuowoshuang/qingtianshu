"""策略池 market fields live dry-run 安全封装（不写 DB）。

流程：
1. 检查配置（不打印 token）
2. 检查 circuit
3. 先运行 diagnose_tushare_daily_basic_access.py 的 minimal 对照：
   - stock_basic/daily 都失败 → 停止（sourceMode/token/日期/样本问题）
   - daily 成功但 daily_basic 失败 → 停止并输出 permission_suspected
   - daily_basic minimal 成功 → 再运行 full_fields
   - full_fields 成功并拿到 turnover_rate 或 dv_ratio/dv_ttm → 再运行 backfill dry-run
   - 只拿到 pe/pb 没有目标字段 → 不建议 apply
4. daily_basic 全 rows=0 时绝不继续 backfill dry-run
5. 输出是否建议 apply（不执行 apply）
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BACKEND_DIR = os.path.join(os.path.dirname(__file__), "..")


def _run(cmd: list[str]) -> tuple[int, str, str]:
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=BACKEND_DIR, timeout=120, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout, r.stderr


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--codes", type=str, default="000001,002142,002027")
    parser.add_argument("--max-codes", type=int, default=3)
    parser.add_argument("--date-fallback-days", type=int, default=5)
    parser.add_argument("--source-mode", choices=["official", "proxy"], default="official")
    parser.add_argument("--http-url", type=str, default="", help="proxy 临时 http-url，不写入 .env")
    parser.add_argument("--ignore-env-http-url", action="store_true", default=False)
    parser.add_argument("--confirm-live", action="store_true", default=False)
    args = parser.parse_args()

    print("=" * 60)
    print("策略池 market fields live dry-run 安全封装")
    print("=" * 60)

    # 1. 配置检查 + sourceMode 解析（不写 .env）
    sys.path.insert(0, BACKEND_DIR)
    from app.services.data_provider import tushare_safe_client
    tushare_safe_client.refresh_config()
    token_exists = bool(tushare_safe_client._token)
    source_mode, endpoint, http_url_from = tushare_safe_client.resolve_source_mode(
        cli_source_mode=args.source_mode, cli_http_url=args.http_url or None,
        ignore_env_http_url=args.ignore_env_http_url,
    )
    if source_mode == "proxy" and not endpoint:
        result = {"overall": "FAIL_CONFIG", "sourceMode": "proxy", "doNotRunReason": "proxy 但无 http-url 且 env 无 TUSHARE_HTTP_URL"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    http_url_override = endpoint if source_mode == "proxy" else ""
    print(f"sourceMode: {source_mode}  endpoint: {endpoint}  httpUrlFrom: {http_url_from}  tokenExists: {token_exists}")

    if not token_exists:
        result = {"overall": "FAIL_CONFIG", "sourceMode": source_mode, "doNotRunReason": "token 缺失"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    # 2. circuit 检查（按 sourceMode+endpoint 隔离）
    from app.services.data_provider import proxy_circuit_breaker
    circuit_key = proxy_circuit_breaker.build_circuit_key(source_mode, endpoint, "daily_basic")
    circuit = proxy_circuit_breaker.snapshot(key=circuit_key)
    circuit_status = circuit.get("status", "unknown")
    print(f"circuitKey: {circuit_key}  circuitStatus: {circuit_status}")
    if circuit_status == "open":
        result = {
            "overall": "FAIL_RATE_LIMITED",
            "sourceMode": source_mode,
            "circuitKey": circuit_key,
            "circuitStatus": circuit_status,
            "coolDownUntil": circuit.get("coolDownUntil"),
            "doNotRunReason": f"circuit open for {circuit_key}，冷却中",
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    # 3. 先运行 diagnose minimal 对照（stock_basic + daily + daily_basic minimal）
    #    用于区分 token/权限/日期/样本/sourceMode 问题，再决定是否继续
    diag_codes = ",".join([s.strip() for s in args.codes.split(",") if s.strip()][: args.max_codes])
    diag_cmd = [
        sys.executable, "scripts/diagnose_tushare_daily_basic_access.py",
        "--source-mode", source_mode,
        "--codes", diag_codes,
        "--dates", _latest_trade_date(),
        "--confirm-live", "--sleep-seconds", "2",
        "--max-codes", str(args.max_codes), "--max-dates", "1",
    ]
    if source_mode == "proxy":
        diag_cmd += ["--http-url", endpoint]
    print(f"--- 运行 diagnose minimal 对照: {' '.join(diag_cmd)} ---")
    rc, out, err = _run(diag_cmd)
    print(out)
    if rc != 0:
        result = {"overall": "FAIL_DIAGNOSE", "sourceMode": source_mode, "returncode": rc, "stderr": err[:200],
                  "doNotRunReason": "diagnose minimal 对照失败，停止"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    diag_summary = _parse_diagnose_conclusion(out)
    conclusion = diag_summary.get("topConclusion", "unknown")

    # 3a. stock_basic/daily 都失败 → 停止
    if conclusion in ("auth_failed", "source_mode_failed"):
        result = {"overall": "FAIL_AUTH_OR_SOURCE", "sourceMode": source_mode, "diagnoseSummary": diag_summary,
                  "doNotRunReason": "stock_basic/daily 都失败，token/sourceMode/网络问题，停止"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    # 3b. rate_limited → 停止
    if conclusion == "rate_limited":
        result = {"overall": "FAIL_RATE_LIMITED", "sourceMode": source_mode, "diagnoseSummary": diag_summary,
                  "doNotRunReason": "diagnose 触发 rate_limited，停止"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    # 3c. daily 成功但 daily_basic 空 → permission_suspected，停止
    if conclusion == "daily_basic_unavailable_or_permission_suspected":
        result = {"overall": "FAIL_PERMISSION_SUSPECTED", "sourceMode": source_mode, "diagnoseSummary": diag_summary,
                  "doNotRunReason": "daily 有数据但 daily_basic rows=0，daily_basic 权限/接口问题，停止并输出 permission_suspected"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    # 3d. 日期/样本无数据 → 停止
    if conclusion in ("date_no_data", "symbol_no_data"):
        result = {"overall": "WARN_NO_DATA", "sourceMode": source_mode, "diagnoseSummary": diag_summary,
                  "doNotRunReason": f"{conclusion}：检查日期是否交易日、symbol 是否有效，停止"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    # 3e. daily_basic 全 rows=0 → 绝不继续 backfill dry-run
    if conclusion in ("unknown",) and diag_summary.get("dbMinRowsTotal", 0) == 0:
        result = {"overall": "WARN_DAILY_BASIC_ALL_EMPTY", "sourceMode": source_mode, "diagnoseSummary": diag_summary,
                  "doNotRunReason": "daily_basic 全 rows=0，不继续 backfill dry-run"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    # 3f. field_set_failed → minimal 有 core/full 失败，停止
    if conclusion == "field_set_failed":
        result = {"overall": "FAIL_FIELD_SET", "sourceMode": source_mode, "diagnoseSummary": diag_summary,
                  "doNotRunReason": "minimal 有数据但 core/full 失败，字段问题，停止"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    # 4. daily_basic minimal 成功 → 运行 probe（含 full_fields + daily 对照）
    probe_cmd = [
        sys.executable, "scripts/probe_tushare_daily_basic_fields.py",
        "--codes", args.codes,
        "--confirm-live",
        "--max-codes", str(args.max_codes),
        "--date-fallback-days", str(args.date_fallback_days),
        "--source-mode", source_mode,
    ]
    if source_mode == "proxy":
        probe_cmd += ["--http-url", endpoint]
    print(f"--- 运行 probe (full fields): {' '.join(probe_cmd)} ---")
    rc, out, err = _run(probe_cmd)
    print(out)
    if rc != 0:
        result = {"overall": "FAIL_PROBE", "sourceMode": source_mode, "returncode": rc, "stderr": err[:200]}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    # 解析 probe 结果
    probe_summary = {"turnoverRateFound": 0, "dvRatioOrDvTtmFound": 0, "errorTypes": []}
    for line in out.splitlines():
        if "turnoverRateFound:" in line:
            probe_summary["turnoverRateFound"] = int(line.split(":")[1].strip())
        if "dvRatioOrDvTtmFound:" in line:
            probe_summary["dvRatioOrDvTtmFound"] = int(line.split(":")[1].strip())
        if "errorTypes:" in line:
            probe_summary["errorTypes"] = line.split(":", 1)[1].strip()

    has_fields = probe_summary["turnoverRateFound"] > 0 or probe_summary["dvRatioOrDvTtmFound"] > 0
    has_auth_error = "auth_error" in str(probe_summary["errorTypes"]) or "proxy_auth_error" in str(probe_summary["errorTypes"])
    has_perm_error = "permission_error" in str(probe_summary["errorTypes"])
    has_rate_limit = "rate_limited" in str(probe_summary["errorTypes"])
    has_db_unavail = "daily_basic_unavailable_or_permission_suspected" in str(probe_summary["errorTypes"])

    if has_auth_error:
        result = {"overall": "FAIL_AUTH", "sourceMode": source_mode, "probeSummary": probe_summary, "doNotRunReason": "auth_error"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    if has_perm_error or has_db_unavail:
        result = {"overall": "FAIL_PERMISSION", "sourceMode": source_mode, "probeSummary": probe_summary,
                  "doNotRunReason": "permission_error / daily_basic_unavailable_or_permission_suspected，token 可能无 daily_basic 权限"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    if has_rate_limit:
        result = {"overall": "FAIL_RATE_LIMITED", "sourceMode": source_mode, "probeSummary": probe_summary, "doNotRunReason": "rate_limited"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    if not has_fields:
        # 只拿到 pe/pb，没有 turnover_rate/dv_ratio/dv_ttm → 不建议 apply
        result = {"overall": "WARN_ONLY_PE_PB", "sourceMode": source_mode, "probeSummary": probe_summary,
                  "doNotRunReason": "probe 未拿到 turnover_rate/dv_ratio/dv_ttm（仅 pe/pb），不建议 apply"}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    # 5. full_fields 成功并拿到目标字段 → 运行 backfill dry-run --refresh-live --confirm-live
    backfill_cmd = [
        sys.executable, "scripts/backfill_strategy_pool_market_fields.py",
        "--dry-run", "--codes", args.codes,
        "--fields", "turnover_rate,dividend_yield",
        "--refresh-live", "--confirm-live",
        "--source-mode", source_mode,
    ]
    if source_mode == "proxy":
        backfill_cmd += ["--http-url", endpoint]
    print(f"--- 运行 backfill dry-run: {' '.join(backfill_cmd)} ---")
    rc, out, err = _run(backfill_cmd)
    print(out)

    # 解析 backfill dry-run
    backfill_summary = {"wouldUpdateRows": 0, "liveCalled": 0, "liveSucceeded": 0, "errorSummary": []}
    for line in out.splitlines():
        if "将修改行数" in line:
            backfill_summary["wouldUpdateRows"] = int(line.split(":")[1].strip().split()[0])
        if "live_called" in line:
            backfill_summary["liveCalled"] = int(line.split("=")[1].strip())
        if "已补全" in line:
            backfill_summary["liveSucceeded"] = int(line.split("turnover_rate+")[1].split(",")[0]) if "turnover_rate+" in line else 0
        if "errorSummary" in line:
            backfill_summary["errorSummary"].append(line.split(":", 1)[1].strip())

    overall = "PASS_CAN_APPLY_SMALL" if backfill_summary["wouldUpdateRows"] > 0 else "WARN_NO_FIELDS_FOUND"
    recommended = ""
    if overall == "PASS_CAN_APPLY_SMALL":
        rec_cmd = f"python scripts/backfill_strategy_pool_market_fields.py --apply --backup --codes {args.codes} --fields turnover_rate,dividend_yield --source-mode {source_mode}"
        if source_mode == "proxy":
            rec_cmd += f" --http-url {endpoint}"
        recommended = rec_cmd
    else:
        recommended = "不建议 apply（wouldUpdateRows=0）"

    result = {
        "overall": overall,
        "sourceMode": source_mode,
        "diagnoseSummary": diag_summary,
        "probeSummary": probe_summary,
        "backfillDryRunSummary": backfill_summary,
        "recommendedNextCommand": recommended,
        "doNotRunReason": "" if overall == "PASS_CAN_APPLY_SMALL" else "wouldUpdateRows=0 或字段未拿到",
    }
    print("=" * 60)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _latest_trade_date() -> str:
    """读取 daily_prices MAX(trade_date) 作为 diagnose 日期。"""
    import sqlite3
    DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")
    if not os.path.exists(DB_PATH):
        return datetime.now().strftime("%Y%m%d")
    c = sqlite3.connect(DB_PATH)
    try:
        row = c.execute("SELECT MAX(trade_date) AS d FROM daily_prices").fetchone()
        return str(row[0]).replace("-", "") if row and row[0] else datetime.now().strftime("%Y%m%d")
    finally:
        c.close()


def _parse_diagnose_conclusion(out: str) -> dict:
    """从 diagnose 脚本 stdout 解析 conclusionSummary 与 dbMinRowsTotal。"""
    summary: dict = {"topConclusion": "unknown", "conclusionSummary": {}, "dbMinRowsTotal": 0}
    for line in out.splitlines():
        if "conclusionSummary:" in line:
            # 形如 conclusionSummary: {'api_available': 4, ...}
            payload = line.split(":", 1)[1].strip()
            try:
                summary["conclusionSummary"] = eval(payload, {"__builtins__": {}}, {})
            except Exception:
                pass
    cs = summary["conclusionSummary"]
    if cs:
        # 选计数最高的 conclusion
        summary["topConclusion"] = max(cs.items(), key=lambda kv: kv[1])[0]
    # 统计 db_min 行数（从对照表行解析）
    db_min_total = 0
    for line in out.splitlines():
        if "|" in line and "db_min" in line.lower():
            continue
        # 对照表头之后的数据行：sym | date | sb | daily | db_min | db_core | db_full | conclusion
        parts = [p.strip() for p in line.split("|")]
        if len(parts) == 8 and parts[0].isdigit() is False and parts[0] not in ("symbol", ""):
            try:
                db_min_total += int(parts[4])
            except (ValueError, IndexError):
                pass
    summary["dbMinRowsTotal"] = db_min_total
    return summary


if __name__ == "__main__":
    sys.exit(main())
