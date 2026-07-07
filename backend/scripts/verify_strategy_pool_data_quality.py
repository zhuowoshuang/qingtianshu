"""策略股票池数据质量验证（只读，HTTP 优先，sqlite fallback）。Windows GBK 兼容。"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")
MOJIBAKE_FRAGMENTS = ("浼", "锛", "鏈", "鏂", "涓", "鎶", "鐢", "ä", "å", "é", "£", "Ž", "姘", "蹇", "鑾", "椋庨櫓", "浼樺娍")


def _row_dict(cur, row):
    return {k: row[i] for i, k in enumerate(d[0] for d in cur.description)}


def check_http(base_url):
    msgs = []
    if not base_url:
        return "WARN", ["未指定 --http，跳过 HTTP 检查"], None
    try:
        import requests
    except ImportError:
        return "WARN", ["requests 未安装，跳过 HTTP 检查"], None
    try:
        r = requests.get(base_url.rstrip("/") + "/api/strategy-pools", timeout=8)
    except Exception as e:
        return "WARN", [f"backend unavailable: {e}"], None
    if r.status_code != 200:
        return "WARN", [f"HTTP {r.status_code}"], None
    data = r.json()
    fails = _validate_payload(data, msgs)
    if fails:
        return "FAIL", fails, data
    return "PASS", msgs, data


def _scan_mojibake(obj):
    count = 0
    def walk(o):
        nonlocal count
        if isinstance(o, str):
            if any(frag in o for frag in MOJIBAKE_FRAGMENTS):
                count += 1
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(obj)
    return count


def _validate_payload(data, msgs):
    fails = []
    mojibake = _scan_mojibake(data)
    msgs.append(f"mojibakeCount={mojibake}")
    if mojibake > 0:
        fails.append(f"poolLogic/riskReminder 仍含乱码片段 {mojibake} 处")
    schemes = data.get("schemes", [])
    ready = sum(1 for s in schemes if s.get("status") == "READY")
    not_ready_reasons = {}
    for s in schemes:
        if s.get("status") == "NOT_READY":
            reasons = s.get("notReadyReason", [])
            not_ready_reasons[s["schemeId"]] = reasons
            if not reasons:
                fails.append(f"{s['schemeId']}: NOT_READY 但无 notReadyReason")
    msgs.append(f"schemeReadyCount={ready}/{len(schemes)}")
    msgs.append(f"notReadyReasons={not_ready_reasons}")
    all_items = data.get("allItems", [])
    risk_items = data.get("riskItems", [])
    msgs.append(f"allItemsCount={len(all_items)}")
    msgs.append(f"riskItemsCount={len(risk_items)}")
    if all_items:
        with_concept = sum(1 for it in all_items if it.get("concepts"))
        msgs.append(f"conceptCoverage={with_concept}/{len(all_items)}")
        for it in all_items:
            if it.get("concepts"):
                cs = it.get("conceptSource", "")
                if cs not in ("local_mapping", "database", "real_calculated"):
                    fails.append(f"{it.get('symbol')}: conceptSource={cs} 非法")
            else:
                if "concepts" not in (it.get("missingFields") or []):
                    fails.append(f"{it.get('symbol')}: concepts 为空但 missingFields 未含 concepts")
    return fails


def check_sqlite():
    msgs = []
    if not os.path.exists(DB_PATH):
        return "WARN", [f"DB 不存在: {DB_PATH}"]
    c = sqlite3.connect(DB_PATH)
    c.row_factory = _row_dict
    try:
        total = c.execute("SELECT COUNT(*) AS n FROM stocks").fetchone()["n"]
        ind = c.execute("SELECT COUNT(*) AS n FROM stocks WHERE industry IS NOT NULL AND length(trim(industry))>0").fetchone()["n"]
        msgs.append(f"industryCoverage={ind}/{total} ({ind*100//total if total else 0}%)")
        latest = c.execute("SELECT MAX(trade_date) AS d FROM daily_prices").fetchone()["d"]
        if latest:
            total_dp = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE trade_date=?", (latest,)).fetchone()["n"]
            tr = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE trade_date=? AND turnover_rate>0", (latest,)).fetchone()["n"]
            dy = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE trade_date=? AND dividend_yield>0", (latest,)).fetchone()["n"]
            msgs.append(f"turnoverRateCoverage_gt0={tr}/{total_dp}")
            msgs.append(f"dividendYieldCoverage_gt0={dy}/{total_dp}")
        rows = c.execute("SELECT reason_summary FROM stock_scores WHERE reason_summary IS NOT NULL AND length(reason_summary)>0").fetchall()
        moji = sum(1 for r in rows if any(frag in r["reason_summary"] for frag in MOJIBAKE_FRAGMENTS))
        msgs.append(f"reasonSummaryMojibake={moji}/{len(rows)}")
        import json
        m = json.load(open(os.path.join(os.path.dirname(__file__), "..", "app", "services", "data_provider", "concept_mapping.json"), encoding="utf-8"))
        msgs.append(f"conceptMappingSymbols={len(m)}")
        return "PASS", msgs
    except Exception as e:
        return "FAIL", [f"查询异常: {e}"]
    finally:
        c.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--http", default="")
    args = parser.parse_args()
    print("=" * 60)
    print("策略股票池数据质量验证")
    print("=" * 60)
    http_status, http_msgs, _ = check_http(args.http)
    print(f"HTTP_CHECK: {http_status}")
    for m in http_msgs:
        print(f"  {m}")
    sql_status, sql_msgs = check_sqlite()
    print(f"SQLITE_CHECK: {sql_status}")
    for m in sql_msgs:
        print(f"  {m}")
    final = "FAIL" if (http_status == "FAIL" or sql_status == "FAIL") else "PASS"
    print("-" * 60)
    print(f"结论: {final}" + ("（含 WARN 可接受）" if final == "PASS" else ""))
    return 1 if final == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
