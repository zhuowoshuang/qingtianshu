"""补全 daily_prices.turnover_rate / dividend_yield（dry-run 优先，0 值视为缺失，live 需双确认，apply 多重保护）。

字段映射（本轮修复）：
- turnover_rate ← daily_basic.turnover_rate
- dividend_yield ← daily_basic.dv_ratio（优先）/ dv_ttm（fallback），单位 %，DB 保留 % 不除 100
- 0.0 / NULL 均视为缺失，参与补全候选
- 已有 >0 值不覆盖（--no-overwrite-valid 默认 true）

增强诊断输出（本轮新增）：
- eligibleRows / cacheHitRows / liveEligibleRows / liveCalled / liveSucceeded
- turnover_rate_found / dv_ratio_found / dv_ttm_found
- wouldUpdateRows / skippedNoDailyPrice / skippedExistingValid / skippedNoSourceData
- errorSummary（按 errorType 聚合）

apply 保护（本轮新增）：
- wouldUpdateRows=0 直接退出，不创建空备份
- live 失败率 >50% 不允许 apply
- 所有新值为 null/0 不允许 apply
- codes >20 需 --confirm-large-apply
- apply 后输出修改前后对比
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")
BACKUP_DIR = os.path.join(os.path.dirname(__file__), "..", "backups")


def _mask_token(tok: str) -> str:
    if not tok:
        return ""
    if len(tok) <= 6:
        return "***"
    return f"{tok[:3]}***{tok[-3:]}"


def _read_cache_valuation(symbol: str) -> dict | None:
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from app.services.cache import stock_cache
        cached, _ = stock_cache.get("valuation", symbol)
        return cached
    except Exception:
        return None


def _classify_live_error(error: str) -> str:
    """分类 live daily_basic 异常文案。

    上一轮根因：18 次 rows=0 被标 unknown_error，实际文案是中文限流
    「抱歉，您访问接口(daily_basic)频率超限(1次/分钟)」。本轮补齐中英文关键字，
    不再用 unknown_error 描述 rows=0。
    """
    lowered = (error or "").lower()
    raw = error or ""
    if "invalid token" in lowered or "authentication" in lowered or "invalid tenant" in lowered:
        return "auth_error"
    if "permission" in lowered or "not authorized" in lowered or "权限" in raw or "无权" in raw or "未授权" in raw:
        return "permission_error"
    if ("rate limit" in lowered or "too many" in lowered or "server refused" in lowered
            or "频率超限" in raw or "频次" in raw or "超限" in raw or "限流" in raw or "请求过于频繁" in raw):
        return "rate_limited"
    if "timeout" in lowered:
        return "timeout"
    if "ssl" in lowered or "connection" in lowered:
        return "network_error"
    # 带异常文案但未命中分类 → invalid_params（字段/参数更可能），不再用 unknown_error
    return "invalid_params"


def _fetch_live_daily_basic(symbol: str, *, source_mode: str = "official",
                            endpoint: str = "api.tushare.pro", http_url_override: str = "") -> tuple[dict | None, str | None]:
    """显式 live 请求 Tushare daily_basic。返回 (data, errorType)。

    circuit 按 sourceMode+endpoint+daily_basic 隔离：official 的 open 不阻止 proxy。
    """
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from app.services.data_provider.proxy_circuit_breaker import build_circuit_key, snapshot as circuit_snapshot
        key = build_circuit_key(source_mode, endpoint, "daily_basic")
        circuit = circuit_snapshot(key=key)
        if circuit.get("status") == "open":
            return None, "rate_limited"
        from app.services.data_provider.tushare_provider import get_daily_basic
        val = get_daily_basic(symbol, source_mode=source_mode, endpoint=endpoint,
                              http_url_override=http_url_override)
        time.sleep(2)
        if not val:
            return None, "empty_response"
        return {
            "turnover_rate": val.turnover_rate,
            "turnover_rate_f": val.turnover_rate_f,
            "dv_ratio": val.dv_ratio,
            "dv_ttm": val.dv_ttm,
        }, None
    except Exception as e:
        err = _classify_live_error(str(e))
        # proxy invalid tenant key → proxy_auth_error（脚本层映射）
        if source_mode == "proxy" and err == "auth_error":
            return None, "proxy_auth_error"
        return None, err


def _is_missing(val) -> bool:
    """0.0 / NULL 均视为缺失。"""
    return val is None or val <= 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--apply", dest="dry_run", action="store_false")
    parser.add_argument("--codes", type=str, default="")
    parser.add_argument("--max-codes", type=int, default=0)
    parser.add_argument("--fields", type=str, default="turnover_rate,dividend_yield")
    parser.add_argument("--refresh-live", action="store_true", default=False)
    parser.add_argument("--confirm-live", action="store_true", default=False)
    parser.add_argument("--use-cache", action="store_true", default=True)
    parser.add_argument("--no-overwrite-valid", action="store_true", default=True)
    parser.add_argument("--backup", action="store_true", default=True)
    parser.add_argument("--date", type=str, default="")
    parser.add_argument("--confirm-large-apply", action="store_true", default=False, help="codes>20 时必须")
    parser.add_argument("--source-mode", choices=["official", "proxy"], default="official")
    parser.add_argument("--http-url", type=str, default="", help="proxy 临时 http-url，不写入 .env")
    parser.add_argument("--ignore-env-http-url", action="store_true", default=False)
    parser.add_argument("--sleep-seconds", type=float, default=0.0)
    parser.add_argument("--unsafe-rate-limit", action="store_true", default=False,
                        help="允许 official --sleep-seconds < 65（默认拒绝，自动提升到 65）")
    args = parser.parse_args()
    write = not args.dry_run

    # live 双确认
    live_enabled = args.refresh_live and args.confirm_live
    if args.refresh_live and not args.confirm_live:
        print("FAIL: --refresh-live 必须配合 --confirm-live 才能请求 Tushare live")
        return 1

    # sourceMode / endpoint 解析（不写 .env）
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from app.services.data_provider import tushare_safe_client
    tushare_safe_client.refresh_config()
    source_mode, endpoint, http_url_from = tushare_safe_client.resolve_source_mode(
        cli_source_mode=args.source_mode, cli_http_url=args.http_url or None,
        ignore_env_http_url=args.ignore_env_http_url,
    )
    if source_mode == "proxy" and not endpoint:
        print("FAIL: --source-mode proxy 但无 --http-url 且 .env 未配置 TUSHARE_HTTP_URL → CONFIG_ERROR")
        return 1
    http_url_override = endpoint if source_mode == "proxy" else ""

    # 频率策略：official daily_basic free tier = 1次/分钟，默认 65s
    if args.sleep_seconds <= 0:
        args.sleep_seconds = 65.0 if (source_mode == "official" and live_enabled) else 2.0
    effective_sleep = args.sleep_seconds
    if live_enabled and source_mode == "official" and effective_sleep < 65 and not args.unsafe_rate_limit:
        print(f"WARN: official daily_basic free tier = 1次/分钟，--sleep-seconds={effective_sleep} < 65，自动提升到 65（传 --unsafe-rate-limit 可绕过，本轮禁止）")
        effective_sleep = 65.0

    if live_enabled and source_mode == "official":
        print(f"INFO: official 模式，将走 api.tushare.pro（注意 daily_basic 1次/分钟限流）")
    if live_enabled and source_mode == "proxy":
        print(f"INFO: proxy 模式，endpoint={endpoint}（命令行临时，不写 .env）")

    target_fields = [f.strip() for f in args.fields.split(",") if f.strip()]
    if not all(f in ("turnover_rate", "dividend_yield") for f in target_fields):
        print("FAIL: --fields 仅支持 turnover_rate,dividend_yield")
        return 1

    # apply 保护：codes>20 需 --confirm-large-apply
    codes_filter = [s.strip() for s in args.codes.split(",") if s.strip()] if args.codes else []
    if write and len(codes_filter) > 20 and not args.confirm_large_apply:
        print(f"FAIL: codes={len(codes_filter)} > 20，必须 --confirm-large-apply 才能 apply")
        return 1

    if not os.path.exists(DB_PATH):
        print(f"FAIL: DB 不存在 {DB_PATH}")
        return 1

    # 配置状态输出（不覆盖前面已解析的 source_mode/endpoint）
    try:
        token_exists = bool(tushare_safe_client._token)
        token_masked = _mask_token(tushare_safe_client._token)
    except Exception:
        token_exists = False
        token_masked = ""
    print(f"sourceMode: {source_mode}")
    print(f"endpoint: {endpoint}")
    print(f"httpUrlFrom: {http_url_from}")
    print(f"tokenExists: {token_exists}")
    print(f"tokenMasked: {token_masked}")
    print(f"effectiveSleepSeconds: {effective_sleep}")
    if source_mode == "proxy":
        from app.services.data_provider.proxy_circuit_breaker import build_circuit_key, snapshot as cb_snap
        ck = build_circuit_key(source_mode, endpoint, "daily_basic")
        print(f"circuitKey: {ck}")
        print(f"circuitStatus: {cb_snap(key=ck).get('status')}")

    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row

    latest = args.date or c.execute("SELECT MAX(trade_date) AS d FROM daily_prices").fetchone()["d"]
    if not latest:
        print("WARN: daily_prices 无数据")
        c.close()
        return 0
    latest = str(latest).replace("-", "")

    total_dp = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE trade_date=?", (latest,)).fetchone()["n"]
    tr_before = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE trade_date=? AND turnover_rate>0", (latest,)).fetchone()["n"]
    dy_before = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE trade_date=? AND dividend_yield>0", (latest,)).fetchone()["n"]

    # 查询缺字段的股票（0 或 NULL 均视为缺失）
    conditions = []
    if "turnover_rate" in target_fields:
        conditions.append("(dp.turnover_rate IS NULL OR dp.turnover_rate <= 0)")
    if "dividend_yield" in target_fields:
        conditions.append("(dp.dividend_yield IS NULL OR dp.dividend_yield <= 0)")
    cond_sql = " OR ".join(conditions) if conditions else "1=1"

    sql = f"""SELECT dp.id, dp.stock_id, s.symbol, s.name, dp.turnover_rate, dp.dividend_yield
             FROM daily_prices dp JOIN stocks s ON dp.stock_id=s.id
             WHERE dp.trade_date=? AND ({cond_sql})"""
    params: list = [latest]
    if codes_filter:
        placeholders = ",".join(["?"] * len(codes_filter))
        sql += f" AND s.symbol IN ({placeholders})"
        params.extend(codes_filter)
    sql += " ORDER BY s.symbol"
    if args.max_codes > 0:
        sql += f" LIMIT {args.max_codes}"
    rows = c.execute(sql, params).fetchall()

    # ── 增强诊断计数器 ──
    eligible_rows = len(rows)
    cache_hit_rows = 0
    live_eligible_rows = 0
    live_called = 0
    live_succeeded = 0
    live_failed = 0
    tr_found = 0
    dy_found = 0
    dvtm_found = 0
    would_update_rows = 0
    skipped_no_daily_price = 0
    skipped_existing_valid = 0
    skipped_no_source = 0
    error_summary: dict[str, int] = {}
    filled_records = []

    for row in rows:
        symbol = row["symbol"]
        new_tr = new_dy = None
        source = None

        # 已有 >0 值跳过（不覆盖）
        has_valid_tr = row["turnover_rate"] is not None and row["turnover_rate"] > 0
        has_valid_dy = row["dividend_yield"] is not None and row["dividend_yield"] > 0
        if args.no_overwrite_valid:
            if has_valid_tr and "turnover_rate" in target_fields:
                skipped_existing_valid += 1
            if has_valid_dy and "dividend_yield" in target_fields:
                skipped_existing_valid += 1

        # 优先级：cache valuation
        if args.use_cache:
            cached_val = _read_cache_valuation(symbol)
            if cached_val:
                if "turnover_rate" in target_fields and _is_missing(row["turnover_rate"]):
                    cv = cached_val.get("turnover_rate")
                    if cv is not None and cv > 0:
                        new_tr = cv
                        cache_hit_rows += 1
                if "dividend_yield" in target_fields and _is_missing(row["dividend_yield"]):
                    cv = cached_val.get("dividend_yield") or cached_val.get("dv_ratio")
                    if cv is not None and cv > 0:
                        new_dy = cv
                        cache_hit_rows += 1
                if new_tr is not None or new_dy is not None:
                    source = "tushare_cache"

        # 优先级：live daily_basic
        if live_enabled and (new_tr is None or new_dy is None):
            live_eligible_rows += 1
            live_data, err_type = _fetch_live_daily_basic(
                symbol, source_mode=source_mode, endpoint=endpoint,
                http_url_override=http_url_override,
            )
            live_called += 1
            if err_type:
                live_failed += 1
                error_summary[err_type] = error_summary.get(err_type, 0) + 1
                # proxy auth/rate_limited 立即停止后续 live 请求
                if err_type in ("proxy_auth_error", "rate_limited") and source_mode == "proxy":
                    print(f"FAIL: proxy live 出现 {err_type}，立即停止后续 live 请求")
                    break
            elif live_data:
                live_succeeded += 1
                if "turnover_rate" in target_fields and new_tr is None:
                    lv = live_data.get("turnover_rate")
                    if lv is not None and lv > 0:
                        new_tr = lv
                        tr_found += 1
                        source = "tushare_proxy_live"
                if "dividend_yield" in target_fields and new_dy is None:
                    dv = live_data.get("dv_ratio")
                    if dv is None or dv <= 0:
                        dv = live_data.get("dv_ttm")
                        if dv is not None and dv > 0:
                            dvtm_found += 1
                    if dv is not None and dv > 0:
                        new_dy = dv
                        dy_found += 1
                        source = "tushare_proxy_live"

        # 不覆盖已有 >0 值
        if args.no_overwrite_valid:
            if has_valid_tr:
                new_tr = None
            if has_valid_dy:
                new_dy = None

        if new_tr is not None or new_dy is not None:
            would_update_rows += 1
            filled_records.append({
                "dp_id": row["id"], "symbol": symbol, "name": row["name"],
                "trade_date": str(latest),
                "turnover_rate_before": row["turnover_rate"], "turnover_rate_after": new_tr,
                "dividend_yield_before": row["dividend_yield"], "dividend_yield_after": new_dy,
                "marketFieldSource": source, "updated_at": datetime.now().isoformat(timespec="seconds"),
            })
            if write:
                updates, vals = [], []
                if new_tr is not None:
                    updates.append("turnover_rate=?"); vals.append(new_tr)
                if new_dy is not None:
                    updates.append("dividend_yield=?"); vals.append(new_dy)
                vals.append(row["id"])
                c.execute(f"UPDATE daily_prices SET {','.join(updates)} WHERE id=?", vals)
        else:
            if not has_valid_tr and not has_valid_dy:
                skipped_no_source += 1

    # ── apply 保护 ──
    if write:
        # wouldUpdateRows=0 直接退出，不创建空备份
        if would_update_rows == 0:
            print(f"FAIL: wouldUpdateRows=0，不执行 apply，不创建空备份")
            c.close()
            return 1
        # live 失败率 >50% 不允许 apply
        if live_enabled and live_called > 0 and live_failed / live_called > 0.5:
            print(f"FAIL: live 失败率 {live_failed}/{live_called} >50%，不允许 apply")
            c.close()
            return 1
        # 所有新值为 null/0 不允许 apply
        all_null = all(r["turnover_rate_after"] is None and r["dividend_yield_after"] is None for r in filled_records)
        if all_null:
            print("FAIL: 所有新值为 null/0，不允许 apply")
            c.close()
            return 1

    backup_path = None
    if write and filled_records and args.backup:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        backup_path = os.path.join(BACKUP_DIR, f"strategy_pool_market_fields_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        with open(backup_path, "w", encoding="utf-8") as f:
            json.dump({"filled_at": datetime.now().isoformat(timespec="seconds"), "records": filled_records}, f, ensure_ascii=False, indent=2)
        c.commit()

    tr_after = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE trade_date=? AND turnover_rate>0", (latest,)).fetchone()["n"]
    dy_after = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE trade_date=? AND dividend_yield>0", (latest,)).fetchone()["n"]
    c.close()

    # ── 增强诊断输出 ──
    print("=" * 60)
    print(f"策略池市场字段补全 ({'dry-run' if not write else 'WRITE'})  trade_date={latest}")
    print("=" * 60)
    print(f"sourceMode: {source_mode}  endpoint: {endpoint}  tokenExists: {token_exists}  tokenMasked: {token_masked}")
    print(f"target_fields: {target_fields}")
    print(f"live_enabled: {live_enabled} (liveCalled={live_called}, liveSucceeded={live_succeeded}, liveFailed={live_failed})")
    print(f"eligibleRows: {eligible_rows}")
    print(f"cacheHitRows: {cache_hit_rows}")
    print(f"liveEligibleRows: {live_eligible_rows}")
    print(f"liveCalled: {live_called}  liveSucceeded: {live_succeeded}")
    print(f"fieldFound: turnover_rate={tr_found}, dv_ratio={dy_found}, dv_ttm={dvtm_found}")
    print(f"wouldUpdateRows: {would_update_rows}")
    print(f"skippedNoDailyPrice: {skipped_no_daily_price}")
    print(f"skippedExistingValid: {skipped_existing_valid}")
    print(f"skippedNoSourceData: {skipped_no_source}")
    print(f"errorSummary: {error_summary}")
    print(f"turnover_rate>0 before: {tr_before}/{total_dp}  after: {tr_after}/{total_dp}")
    print(f"dividend_yield>0 before: {dy_before}/{total_dp}  after: {dy_after}/{total_dp}")
    if backup_path:
        print(f"备份文件: {backup_path}")
    print("--- 补全示例（前 10）---")
    for r in filled_records[:10]:
        print(f"  {r['symbol']} {r['name']}: tr={r['turnover_rate_before']}→{r['turnover_rate_after']}, dy={r['dividend_yield_before']}→{r['dividend_yield_after']} (source={r['marketFieldSource']})")
    if not write and would_update_rows == 0 and eligible_rows > 0:
        print("-" * 60)
        print(f"wouldUpdateRows=0 原因：eligibleRows={eligible_rows} 但 cacheHitRows={cache_hit_rows} liveSucceeded={live_succeeded}，无可用数据源")
    if not write and would_update_rows > 0:
        print("-" * 60)
        print("dry-run 未写库。确认后用 --apply 执行实际补全。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
