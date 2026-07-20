"""数据覆盖审计脚本"""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "stock_agent.db"


def main():
    db = sqlite3.connect(str(DB_PATH))
    c = db.cursor()

    print("=== 清数智算数据覆盖审计报告 ===\n")

    # 股票总数
    c.execute("SELECT count(*) FROM stocks")
    total_stocks = c.fetchone()[0]
    print(f"stocks 总数: {total_stocks}")

    # industry 覆盖
    c.execute("SELECT count(DISTINCT id) FROM stocks WHERE industry IS NOT NULL AND industry != ''")
    ind = c.fetchone()[0]
    print(f"industry 覆盖: {ind}/{total_stocks} ({ind/total_stocks*100:.1f}%)")

    # 行情覆盖
    c.execute("SELECT count(DISTINCT stock_id) FROM daily_prices")
    with_price = c.fetchone()[0]
    print(f"有行情的股票: {with_price}/{total_stocks} ({with_price/total_stocks*100:.1f}%)")

    # PE 覆盖
    c.execute("SELECT count(DISTINCT stock_id) FROM daily_prices WHERE pe IS NOT NULL AND pe > 0")
    pe = c.fetchone()[0]
    print(f"PE 覆盖: {pe}/{total_stocks} ({pe/total_stocks*100:.1f}%)")

    # PB 覆盖
    c.execute("SELECT count(DISTINCT stock_id) FROM daily_prices WHERE pb IS NOT NULL AND pb > 0")
    pb = c.fetchone()[0]
    print(f"PB 覆盖: {pb}/{total_stocks} ({pb/total_stocks*100:.1f}%)")

    # 60日行情覆盖
    c.execute("SELECT count(*) FROM (SELECT stock_id, count(*) c FROM daily_prices GROUP BY stock_id HAVING c >= 60)")
    d60 = c.fetchone()[0]
    print(f"60日行情覆盖: {d60}/{total_stocks} ({d60/total_stocks*100:.1f}%)")

    # 120日行情覆盖
    c.execute("SELECT count(*) FROM (SELECT stock_id, count(*) c FROM daily_prices GROUP BY stock_id HAVING c >= 120)")
    d120 = c.fetchone()[0]
    print(f"120日行情覆盖: {d120}/{total_stocks} ({d120/total_stocks*100:.1f}%)")

    # financial_metrics 覆盖
    c.execute("SELECT count(DISTINCT stock_id) FROM financial_metrics")
    fin = c.fetchone()[0]
    print(f"财务指标覆盖: {fin}/{total_stocks} ({fin/total_stocks*100:.1f}%)")

    # valuation_snapshots 覆盖
    try:
        c.execute("SELECT count(DISTINCT symbol) FROM valuation_snapshots")
        val = c.fetchone()[0]
        print(f"估值快照覆盖: {val}/{total_stocks} ({val/total_stocks*100:.1f}%)")
    except:
        print("估值快照: 表不存在")

    # stock_industry_snapshots 覆盖
    try:
        c.execute("SELECT count(DISTINCT symbol) FROM stock_industry_snapshots")
        ind_snap = c.fetchone()[0]
        print(f"行业快照覆盖: {ind_snap}/{total_stocks} ({ind_snap/total_stocks*100:.1f}%)")
    except:
        print("行业快照: 表不存在")

    # market_index_snapshots
    try:
        c.execute("SELECT count(*) FROM market_index_snapshots")
        idx = c.fetchone()[0]
        print(f"指数快照行数: {idx}")
    except:
        print("指数快照: 表不存在")

    # 评分分布
    print("\n=== 评分分布 ===")
    c.execute("SELECT score_source, count(*) FROM stock_scores GROUP BY score_source")
    for r in c.fetchall():
        print(f"  {r[0]}: {r[1]}")

    # data_source_runs
    print("\n=== 最近数据源运行 ===")
    try:
        c.execute("SELECT provider, task_name, status, success_count, failed_count, started_at FROM data_source_runs ORDER BY id DESC LIMIT 10")
        for r in c.fetchall():
            print(f"  {r[0]}:{r[1]} status={r[2]} success={r[3]} failed={r[4]} at={r[5]}")
    except:
        print("  data_source_runs: 表不存在")

    db.close()
    print("\n=== 审计完成 ===")


if __name__ == "__main__":
    main()
