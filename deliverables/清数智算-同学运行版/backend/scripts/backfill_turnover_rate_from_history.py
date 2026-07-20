"""从历史 daily_prices 回填最新交易日的 turnover_rate（dry-run 优先，不请求 live）。

问题：最新交易日 turnover_rate 全为 NULL，但历史有 229859 条非空记录。
策略：取每只股票在最新交易日已有价格记录、但 turnover_rate 为 NULL 的，
      从该股票历史最新非空 turnover_rate 回填（标注 source=database_history）。

不造数据；无历史 turnover_rate 的不回填；dividend_yield 全库无数据不处理。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")
BACKUP_DIR = os.path.join(os.path.dirname(__file__), "..", "backups")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--apply", dest="dry_run", action="store_false")
    parser.add_argument("--codes", type=str, default="", help="只处理指定 symbol，逗号分隔")
    parser.add_argument("--max-codes", type=int, default=0)
    args = parser.parse_args()
    write = not args.dry_run

    if not os.path.exists(DB_PATH):
        print(f"FAIL: DB 不存在 {DB_PATH}")
        return 1

    codes_filter = [s.strip() for s in args.codes.split(",") if s.strip()] if args.codes else []

    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row

    latest = c.execute("SELECT MAX(trade_date) AS d FROM daily_prices").fetchone()["d"]
    if not latest:
        print("WARN: daily_prices 无数据")
        c.close()
        return 0

    # 修复前覆盖
    total_dp = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE trade_date=?", (latest,)).fetchone()["n"]
    tr_before = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE trade_date=? AND turnover_rate IS NOT NULL", (latest,)).fetchone()["n"]

    # 查询最新交易日缺 turnover_rate 的价格记录
    sql = """SELECT dp.id, dp.stock_id, s.symbol, s.name, dp.turnover_rate, dp.close
             FROM daily_prices dp JOIN stocks s ON dp.stock_id=s.id
             WHERE dp.trade_date=? AND dp.turnover_rate IS NULL AND dp.close IS NOT NULL"""
    params: list = [latest]
    if codes_filter:
        placeholders = ",".join(["?"] * len(codes_filter))
        sql += f" AND s.symbol IN ({placeholders})"
        params.extend(codes_filter)
    sql += " ORDER BY s.symbol"
    if args.max_codes > 0:
        sql += f" LIMIT {args.max_codes}"
    rows = c.execute(sql, params).fetchall()

    filled_records = []
    filled_count = 0
    no_history = 0

    for row in rows:
        # 取该股票历史最新非空且 > 0 的 turnover_rate（0 值等同缺失）
        hist = c.execute(
            """SELECT turnover_rate, trade_date FROM daily_prices
               WHERE stock_id=? AND turnover_rate IS NOT NULL AND turnover_rate > 0
               ORDER BY trade_date DESC LIMIT 1""",
            (row["stock_id"],),
        ).fetchone()
        if not hist or hist["turnover_rate"] is None or hist["turnover_rate"] <= 0:
            no_history += 1
            continue
        filled_count += 1
        filled_records.append({
            "dp_id": row["id"],
            "symbol": row["symbol"],
            "name": row["name"],
            "turnover_rate_before": None,
            "turnover_rate_after": hist["turnover_rate"],
            "history_trade_date": str(hist["trade_date"]),
            "marketFieldSource": "database_history",
        })
        if write:
            c.execute("UPDATE daily_prices SET turnover_rate=? WHERE id=?", (hist["turnover_rate"], row["id"]))

    backup_path = None
    if write and filled_records:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        backup_path = os.path.join(BACKUP_DIR, f"turnover_rate_history_backfill_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        with open(backup_path, "w", encoding="utf-8") as f:
            json.dump({"filled_at": datetime.now().isoformat(timespec="seconds"), "records": filled_records}, f, ensure_ascii=False, indent=2)
        c.commit()

    tr_after = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE trade_date=? AND turnover_rate IS NOT NULL", (latest,)).fetchone()["n"]
    c.close()

    print("=" * 60)
    print(f"turnover_rate 历史回填 ({'dry-run' if not write else 'WRITE'})  最新交易日={latest}")
    print("=" * 60)
    print(f"turnoverRateCoverage before: {tr_before}/{total_dp}")
    print(f"turnoverRateCoverage after:  {tr_after}/{total_dp}")
    print(f"待处理(最新日 turnover_rate=NULL 且有 close): {len(rows)}")
    print(f"已回填(从历史最新非空值): {filled_count} (source=database_history)")
    print(f"无历史 turnover_rate: {no_history}")
    if backup_path:
        print(f"备份文件: {backup_path}")
    print("--- 回填示例（前 10）---")
    for r in filled_records[:10]:
        print(f"  {r['symbol']} {r['name']}: turnover_rate={r['turnover_rate_after']} (历史日期={r['history_trade_date']})")
    if not write and filled_count > 0:
        print("-" * 60)
        print("dry-run 未写库。确认后用 --apply 执行实际回填。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
