"""策略池 market fields 覆盖验证（只读）。

输出 latestTradeDate / turnover_rate>0 / dividend_yield>0 / 方案2/3 候选覆盖 / scheme status / PASS/WARN/FAIL。
Windows GBK 兼容：入口 reconfigure stdout/stderr 为 utf-8。
"""
from __future__ import annotations

import os
import sqlite3
import sys

# Windows GBK 兼容
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")

# 有限映射（与 strategy_pool.py 一致）
INDUSTRY_NORMALIZE_MAP = {
    "证券": "证券", "证券业": "证券", "券商": "证券", "券商信托": "证券",
    "银行": "银行", "白酒": "白酒/消费", "饮料制造": "白酒/消费",
    "房地产": "房地产", "房地产开发": "房地产",
}


def normalize_industry(industry):
    if not industry or not industry.strip():
        return None
    ind = industry.strip()
    if ind in INDUSTRY_NORMALIZE_MAP:
        return INDUSTRY_NORMALIZE_MAP[ind]
    for k, v in INDUSTRY_NORMALIZE_MAP.items():
        if k in ind:
            return v
    return ind


def main() -> int:
    if not os.path.exists(DB_PATH):
        print(f"FAIL: DB 不存在 {DB_PATH}")
        return 1
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        latest = c.execute("SELECT MAX(trade_date) AS d FROM daily_prices").fetchone()["d"]
        total_dp = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE trade_date=?", (latest,)).fetchone()["n"] if latest else 0
        tr_nonnull = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE turnover_rate IS NOT NULL").fetchone()["n"]
        tr_gt0 = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE turnover_rate > 0").fetchone()["n"]
        dy_nonnull = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE dividend_yield IS NOT NULL").fetchone()["n"]
        dy_gt0 = c.execute("SELECT COUNT(*) AS n FROM daily_prices WHERE dividend_yield > 0").fetchone()["n"]

        # 67 只 real_calculated 覆盖
        real_tr = c.execute("""SELECT COUNT(*) AS n FROM stocks s JOIN daily_prices dp ON dp.stock_id=s.id
          JOIN stock_scores ss ON ss.stock_id=s.id
          WHERE ss.score_source='real_calculated' AND dp.trade_date=? AND dp.turnover_rate>0""", (latest,)).fetchone()["n"] if latest else 0
        real_dy = c.execute("""SELECT COUNT(*) AS n FROM stocks s JOIN daily_prices dp ON dp.stock_id=s.id
          JOIN stock_scores ss ON ss.stock_id=s.id
          WHERE ss.score_source='real_calculated' AND dp.trade_date=? AND dp.dividend_yield>0""", (latest,)).fetchone()["n"] if latest else 0

        # 方案2候选覆盖
        s2_val = c.execute("""SELECT COUNT(*) AS n FROM stock_scores ss JOIN stocks s ON ss.stock_id=s.id
          WHERE ss.score_source='real_calculated' AND ss.valuation_score>=8""").fetchone()["n"]
        s2_pe = c.execute("""SELECT COUNT(*) AS n FROM stock_scores ss JOIN stocks s ON ss.stock_id=s.id
          JOIN daily_prices dp ON dp.stock_id=s.id AND dp.trade_date=?
          WHERE ss.score_source='real_calculated' AND dp.pe IS NOT NULL AND dp.pe>0 AND dp.pe<=25""", (latest,)).fetchone()["n"] if latest else 0
        s2_dy = c.execute("""SELECT COUNT(*) AS n FROM stock_scores ss JOIN stocks s ON ss.stock_id=s.id
          JOIN daily_prices dp ON dp.stock_id=s.id AND dp.trade_date=?
          WHERE ss.score_source='real_calculated' AND dp.dividend_yield>0""", (latest,)).fetchone()["n"] if latest else 0
        s2_all = c.execute("""SELECT COUNT(*) AS n FROM stock_scores ss JOIN stocks s ON ss.stock_id=s.id
          JOIN daily_prices dp ON dp.stock_id=s.id AND dp.trade_date=?
          WHERE ss.score_source='real_calculated' AND ss.valuation_score>=8 AND dp.pe>0 AND dp.pe<=25 AND dp.dividend_yield>0""", (latest,)).fetchone()["n"] if latest else 0

        # 方案3候选覆盖
        real_rows = c.execute("""SELECT s.symbol, s.industry, ss.trend_score, dp.turnover_rate
          FROM stock_scores ss JOIN stocks s ON ss.stock_id=s.id
          LEFT JOIN daily_prices dp ON dp.stock_id=s.id AND dp.trade_date=?
          WHERE ss.score_source='real_calculated'""", (latest,)).fetchall() if latest else []
        s3_sec = sum(1 for r in real_rows if normalize_industry(r["industry"]) == "证券")
        s3_trend = sum(1 for r in real_rows if (r["trend_score"] or 0) >= 8)
        s3_tr = sum(1 for r in real_rows if r["turnover_rate"] is not None and r["turnover_rate"] > 0)
        s3_all = sum(1 for r in real_rows if normalize_industry(r["industry"]) == "证券" and (r["trend_score"] or 0) >= 8 and r["turnover_rate"] is not None and r["turnover_rate"] > 0)

        print("=" * 60)
        print("策略池 market fields 覆盖验证")
        print("=" * 60)
        print(f"latestTradeDate: {latest}")
        print(f"daily_prices 总数(最新日): {total_dp}")
        print(f"turnover_rate 非空数量(全库): {tr_nonnull}")
        print(f"turnover_rate > 0 数量(全库): {tr_gt0}")
        print(f"dividend_yield 非空数量(全库): {dy_nonnull}")
        print(f"dividend_yield > 0 数量(全库): {dy_gt0}")
        print(f"real_calculated turnover_rate>0 (最新日): {real_tr}")
        print(f"real_calculated dividend_yield>0 (最新日): {real_dy}")
        print(f"方案2候选: valuation>=8={s2_val}, pe_in_(0,25]={s2_pe}, dy>0={s2_dy}, 三者满足={s2_all}")
        print(f"方案3候选: 证券行业={s3_sec}, trend>=8={s3_trend}, tr>0={s3_tr}, 三者满足={s3_all}")

        # 判定
        fails = []
        if dy_gt0 == 0:
            fails.append("FAIL_FIELD_MISSING: dividend_yield>0 全库为 0")
        if tr_gt0 == 0:
            fails.append("FAIL_FIELD_MISSING: turnover_rate>0 全库为 0")

        # 方案状态推断
        s2_status = "READY" if s2_all > 0 else ("NOT_READY" if dy_gt0 == 0 else "NOT_READY")
        s3_status = "READY" if s3_all > 0 else ("NOT_READY" if tr_gt0 == 0 else "NOT_READY")
        print(f"scheme2 status: {s2_status}")
        print(f"scheme3 status: {s3_status}")

        print("-" * 60)
        if fails:
            for f in fails:
                print(f)
            print("结论: FAIL")
            return 1
        if s2_status == "NOT_READY" or s3_status == "NOT_READY":
            print("WARN_RULE_NOT_MATCHED: 字段有覆盖但方案仍 NOT_READY")
            print("结论: PASS（含 WARN）")
            return 0
        print("结论: PASS")
        return 0
    except Exception as e:
        print(f"FAIL: {e}")
        return 1
    finally:
        c.close()


if __name__ == "__main__":
    sys.exit(main())
