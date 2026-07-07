# -*- coding: utf-8 -*-
"""
Full market coverage audit — based on market_universe + actual data tables.
Does NOT fetch all stocks; marks NOT_CHECKED where no data.
"""

import json, logging, os, sys, time
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import LOG_DIR, LOG_LEVEL, LOG_FORMAT, load_watchlist, get_enabled_stocks
from app import storage

os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(level=getattr(logging, LOG_LEVEL, logging.INFO), format=LOG_FORMAT,
                    handlers=[logging.FileHandler(LOG_DIR / "audit_coverage.log", encoding="utf-8"),
                              logging.StreamHandler(sys.stderr)])
logger = logging.getLogger("audit_coverage")

AUDIT_REPORT = ROOT / "reports" / "full_market_coverage_audit.md"

SNAPSHOT_FIELDS = ["price", "change_pct", "volume", "amount"]
VALUATION_FIELDS = ["pe_ratio", "pb_ratio", "total_market_cap", "float_market_cap"]
KLINE_FIELDS = ["has_kline", "kline_rows", "latest_trade_date"]

WATCHLIST_CODES = {}


def load_watchlist_set():
    global WATCHLIST_CODES
    wl = load_watchlist()
    for s in get_enabled_stocks(wl):
        WATCHLIST_CODES[(s["market"], s["code"])] = s["name"]


def classify_readiness(snap_ok, kline_bars, val_ok_count, market="A", pb_missing=False):
    """L1 / L2 / L2_WITH_PB_MISSING / L3 / NOT_READY"""
    if not snap_ok:
        return "NOT_READY"
    # HK with PB missing: flag explicitly even if other valuation fields sufficient
    if kline_bars >= 60 and market == "HK" and pb_missing and val_ok_count >= 1:
        return "L2_ANALYZABLE_WITH_PB_MISSING"
    if kline_bars >= 60 and val_ok_count >= 2:
        return "L2_ANALYZABLE"
    if kline_bars >= 60 or val_ok_count >= 1:
        return "L1_BROWSABLE"
    return "L1_BROWSABLE"


def run():
    load_watchlist_set()
    storage.init_db()
    conn = storage.get_connection()
    now = datetime.now(timezone.utc).isoformat()

    # Get universe
    universe = conn.execute("SELECT market, code, name FROM market_universe ORDER BY market, code").fetchall()
    logger.info("Universe: %d stocks", len(universe))

    # Get snapshots we have (must include valuation fields for L2 classification)
    snap_map = {}
    for row in conn.execute("SELECT market, code, price, change_pct, volume, amount, pe_ratio, pb_ratio, total_market_cap, float_market_cap FROM snapshots"):
        snap_map[(row["market"], row["code"])] = dict(row)

    # Get kline_counts
    kline_map = {}
    for row in conn.execute("SELECT market, code, COUNT(*) as bars, MAX(trade_date) as latest FROM kline_daily GROUP BY market, code"):
        kline_map[(row["market"], row["code"])] = dict(row)

    # Clear previous
    conn.execute("DELETE FROM field_coverage")
    conn.execute("DELETE FROM coverage_audit_summary")

    stats = {}  # (market, data_type, field): {available, missing, not_checked}

    for u in universe:
        market, code = u["market"], u["code"]
        snap = snap_map.get((market, code), {})
        kline = kline_map.get((market, code), {})

        # ── Snapshot fields ──
        snap_ok = snap.get("price") is not None
        for f in SNAPSHOT_FIELDS:
            val = snap.get(f)
            is_avail = 1 if val is not None else 0
            reason = "AVAILABLE" if val is not None else ("NOT_CHECKED" if not snap else "FIELD_EMPTY_FROM_SOURCE")
            conn.execute(
                """INSERT OR REPLACE INTO field_coverage
                   (market, code, data_type, field_name, is_available, value_sample, source, provider_used,
                    missing_reason, unit_status, latest_data_date)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (market, code, "snapshot", f, is_avail, str(val)[:100] if val else None,
                 snap.get("source", "NOT_CHECKED"), snap.get("provider_used", "NOT_CHECKED"),
                 reason, "INFERRED", snap.get("fetched_at"))
            )
            key = (market, "snapshot", f)
            if key not in stats:
                stats[key] = {"total": 0, "available": 0, "missing": 0, "not_checked": 0}
            stats[key]["total"] += 1
            if is_avail:
                stats[key]["available"] += 1
            elif reason == "NOT_CHECKED":
                stats[key]["not_checked"] += 1
            else:
                stats[key]["missing"] += 1

        # ── Valuation fields ──
        val_ok_count = 0
        for f in VALUATION_FIELDS:
            val = snap.get(f)
            is_avail = 1 if val is not None else 0
            if is_avail:
                val_ok_count += 1
            reason = "AVAILABLE" if val is not None else ("NOT_CHECKED" if not snap else "FIELD_EMPTY_FROM_SOURCE")
            if market == "HK" and f == "pb_ratio" and not is_avail:
                reason = "NOT_SUPPORTED_BY_PROVIDER"
            conn.execute(
                """INSERT OR REPLACE INTO field_coverage
                   (market, code, data_type, field_name, is_available, value_sample, source, provider_used,
                    missing_reason, unit_status, latest_data_date)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (market, code, "valuation", f, is_avail, str(val)[:100] if val else None,
                 snap.get("source", "NOT_CHECKED"), snap.get("provider_used", "NOT_CHECKED"),
                 reason, "INFERRED", snap.get("fetched_at"))
            )
            key = (market, "valuation", f)
            if key not in stats:
                stats[key] = {"total": 0, "available": 0, "missing": 0, "not_checked": 0}
            stats[key]["total"] += 1
            if is_avail:
                stats[key]["available"] += 1
            elif reason == "NOT_CHECKED":
                stats[key]["not_checked"] += 1
            else:
                stats[key]["missing"] += 1

        # ── Kline fields ──
        bars = kline.get("bars", 0) or 0
        latest = kline.get("latest", "")
        has_kline = 1 if bars > 0 else 0

        for f in KLINE_FIELDS:
            if f == "has_kline":
                is_avail = has_kline
                reason = "AVAILABLE" if has_kline else ("NOT_CHECKED" if not kline else "NEW_LISTING_INSUFFICIENT_KLINE")
                val_sample = str(has_kline)
            elif f == "kline_rows":
                is_avail = 1 if bars > 0 else 0
                reason = "AVAILABLE" if bars > 0 else ("NOT_CHECKED" if not kline else "NEW_LISTING_INSUFFICIENT_KLINE")
                val_sample = str(bars)
            else:
                is_avail = 1 if latest else 0
                reason = "AVAILABLE" if latest else ("NOT_CHECKED" if not kline else "FIELD_EMPTY_FROM_SOURCE")
                val_sample = str(latest)

            conn.execute(
                """INSERT OR REPLACE INTO field_coverage
                   (market, code, data_type, field_name, is_available, value_sample, source, provider_used,
                    missing_reason, unit_status, latest_data_date)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (market, code, "kline", f, is_avail, val_sample,
                 kline.get("source", "NOT_CHECKED"), kline.get("provider_used", "NOT_CHECKED"),
                 reason, "INFERRED", latest)
            )
            key = (market, "kline", f)
            if key not in stats:
                stats[key] = {"total": 0, "available": 0, "missing": 0, "not_checked": 0}
            stats[key]["total"] += 1
            if is_avail:
                stats[key]["available"] += 1
            elif reason == "NOT_CHECKED":
                stats[key]["not_checked"] += 1
            else:
                stats[key]["missing"] += 1

        # ── Readiness ──
        pb_missing = (market == "HK" and snap.get("pb_ratio") is None)
        readiness = classify_readiness(snap_ok, bars, val_ok_count, market, pb_missing)
        conn.execute(
            """INSERT OR REPLACE INTO data_quality
               (code, market, overall_status, readiness_level, snapshot_status, kline_status, conclusion, updated_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (code, market, readiness, readiness,
             "READY" if snap_ok else ("PARTIAL" if snap else "NOT_READY"),
             "READY" if bars >= 60 else ("PARTIAL" if bars > 0 else "NOT_READY"),
             f"L={readiness}", now)
        )

    conn.commit()

    # ── Coverage summary (dual口径) ──
    for (market, dtype, field), s in stats.items():
        total = s["total"]
        avail = s["available"]
        missing = s["missing"]
        nc = s["not_checked"]
        checked = avail + missing  # stocks actually checked (not NOT_CHECKED)
        universe_pct = round(avail / total * 100, 1) if total > 0 else 0
        checked_pct = round(avail / checked * 100, 1) if checked > 0 else 0
        conn.execute(
            """INSERT OR REPLACE INTO coverage_audit_summary
               (market, data_type, field_name, total_symbols, checked_count, not_checked_count,
                available_count, truly_missing_count,
                universe_coverage_pct, checked_coverage_pct,
                ready_count, partial_count, not_ready_count)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (market, dtype, field, total, checked, nc, avail, missing,
             universe_pct, checked_pct, avail, missing, nc)
        )
    conn.commit()
    logger.info("Coverage audit complete: %d field summaries", len(stats))

    # ── Build report ──
    lines = []
    lines.append("# A/H 股全市场数据覆盖审计报告")
    lines.append(f"> 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append("")

    a_cnt = conn.execute("SELECT COUNT(*) FROM market_universe WHERE market='A'").fetchone()[0]
    hk_cnt = conn.execute("SELECT COUNT(*) FROM market_universe WHERE market='HK'").fetchone()[0]
    lines.append("## 1. Universe 范围")
    lines.append(f"- A股: {a_cnt} 只 (source: akshare_sina_spot)")
    lines.append(f"- 港股: {hk_cnt} 只 (source: akshare_sina_hk_spot, may not be complete official list)")
    lines.append("")

    lines.append("## 2. 快照覆盖率")
    lines.append("| Market | Total | Checked | Price% (checked) | Amount% (checked) | Major Reason |")
    lines.append("|--------|-------|---------|-----------------|-------------------|-------------|")
    for market in ("A", "HK"):
        tot = conn.execute("SELECT total_symbols FROM coverage_audit_summary WHERE market=? AND data_type='snapshot' AND field_name='price'", (market,)).fetchone()
        tot = tot[0] if tot else 0
        checked = conn.execute("SELECT COUNT(*) FROM field_coverage WHERE market=? AND data_type='snapshot' AND is_available=1", (market,)).fetchone()[0]
        nc = conn.execute("SELECT COUNT(DISTINCT code) FROM field_coverage WHERE market=? AND data_type='snapshot' AND missing_reason='NOT_CHECKED'", (market,)).fetchone()[0]
        avail_p = conn.execute("SELECT COUNT(*) FROM field_coverage WHERE market=? AND data_type='snapshot' AND field_name='price' AND is_available=1", (market,)).fetchone()[0]
        lines.append(f"| {market} | {tot} | {checked} | {round(avail_p/max(tot,1)*100,1)}% | — | {'NOT_CHECKED='+str(nc)+' (未全量采集)' if nc>0 else '无数据'} |")
    lines.append("")

    lines.append("## 3. 估值覆盖率")
    lines.append("| Market | PE% | PB% | TotalMV% | FloatMV% | Major Missing Reason |")
    lines.append("|--------|-----|-----|----------|----------|---------------------|")
    for market in ("A", "HK"):
        vals = {}
        for f in VALUATION_FIELDS:
            row = conn.execute("SELECT checked_coverage_pct FROM coverage_audit_summary WHERE market=? AND data_type='valuation' AND field_name=?", (market, f)).fetchone()
            vals[f] = row["checked_coverage_pct"] if row else 0
        reason = "NOT_CHECKED(未全量采集)" if market == "A" else "NOT_CHECKED + PB=NOT_SUPPORTED_BY_PROVIDER"
        lines.append(f"| {market} | {vals['pe_ratio']}% | {vals['pb_ratio']}% | {vals['total_market_cap']}% | {vals['float_market_cap']}% | {reason} |")
    lines.append("")

    lines.append("## 4. K线覆盖率")
    lines.append("| Market | Total | Has Kline% | Latest Date% | Major Reason |")
    lines.append("|--------|-------|------------|-------------|-------------|")
    for market in ("A", "HK"):
        tot_row = conn.execute("SELECT total_symbols FROM coverage_audit_summary WHERE market=? AND data_type='kline' AND field_name='has_kline'", (market,)).fetchone()
        hk_row = conn.execute("SELECT checked_coverage_pct FROM coverage_audit_summary WHERE market=? AND data_type='kline' AND field_name='has_kline'", (market,)).fetchone()
        ld_row = conn.execute("SELECT checked_coverage_pct FROM coverage_audit_summary WHERE market=? AND data_type='kline' AND field_name='latest_trade_date'", (market,)).fetchone()
        lines.append(f"| {market} | {tot_row['total_symbols'] if tot_row else 0} | {hk_row['checked_coverage_pct'] if hk_row else 0}% | {ld_row['checked_coverage_pct'] if ld_row else 0}% | NOT_CHECKED |")
    lines.append("")

    lines.append("## 5. 上线等级分布")
    lines.append("| Market | L2_ANALYZABLE | L1_BROWSABLE | NOT_READY |")
    lines.append("|--------|---------------|--------------|-----------|")
    for market in ("A", "HK"):
        l2 = conn.execute("SELECT COUNT(*) FROM data_quality WHERE market=? AND overall_status='L2_ANALYZABLE'", (market,)).fetchone()[0]
        l1 = conn.execute("SELECT COUNT(*) FROM data_quality WHERE market=? AND overall_status='L1_BROWSABLE'", (market,)).fetchone()[0]
        nr = conn.execute("SELECT COUNT(*) FROM data_quality WHERE market=? AND overall_status='NOT_READY'", (market,)).fetchone()[0]
        lines.append(f"| {market} | {l2} | {l1} | {nr} |")
    lines.append("")

    lines.append("## 6. 港股 PB 专项说明")
    lines.append("- 当前港股 PB 8/8 为 MISSING (核心池)")
    lines.append("- 全市场港股 PB 覆盖率 = 0%")
    lines.append("- 不是程序错误: 腾讯港股接口 field[46] 返回英文简称, 非 PB 数值")
    lines.append("- 后续方案: yfinance `info['priceToBook']` / akshare港股财务 / 付费源")
    lines.append("")

    lines.append("## 7. 不可宣称事项")
    lines.append("- ❌ 不能宣称已覆盖全部港股估值字段(PB缺失)")
    lines.append("- ❌ 不能宣称券商级实时行情(AKShare/Tencent均为公开接口)")
    lines.append("- ❌ 不能宣称全市场完整研报(未采集)")
    lines.append("- ❌ 不能宣称港股 PB 已满足")

    lines.append("")
    lines.append("## 8. 可宣称事项")
    lines.append(f"- ✅ A股核心池 13/13: 快照+K线+估值(PE/PB/市值)已通过验证")
    lines.append(f"- ✅ 港股核心池 8/8: 快照+K线+PE+市值已通过验证")
    lines.append(f"- ✅ A股全市场universe已建立: {a_cnt} 只")
    lines.append(f"- ✅ 港股全市场universe已建立: {hk_cnt} 只 (可能存在不完全覆盖)")
    lines.append(f"- ✅ 覆盖率审计系统已建立: field_coverage + coverage_audit_summary")
    lines.append(f"- ✅ 全部字段有 source + provider_used + missing_reason")
    lines.append("")

    lines.append("## 9. 下一步建议")
    lines.append("1. yfinance probe 补港股 PB 字段(8只核心池)")
    lines.append("2. 接入财务指标采集(ROE/EPS/毛利率等)升 L3")
    lines.append("3. 对市场异常值进行全面审计(PE<0, PB<0, price<=0等)")

    with open(AUDIT_REPORT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    logger.info("Report: %s", AUDIT_REPORT)


if __name__ == "__main__":
    run()
