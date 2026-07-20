"""初始化数据补齐表"""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "stock_agent.db"

TABLES = [
    """CREATE TABLE IF NOT EXISTS data_source_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        provider TEXT NOT NULL,
        task_name TEXT NOT NULL,
        status TEXT NOT NULL,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        requested_count INTEGER DEFAULT 0,
        success_count INTEGER DEFAULT 0,
        failed_count INTEGER DEFAULT 0,
        error_message TEXT,
        params_json TEXT,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS valuation_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        symbol TEXT NOT NULL,
        trade_date TEXT NOT NULL,
        pe_ttm REAL,
        pb_mrq REAL,
        ps_ttm REAL,
        market_cap REAL,
        close REAL,
        source TEXT NOT NULL,
        provider TEXT NOT NULL,
        confidence REAL DEFAULT 0.8,
        raw_json TEXT,
        created_at TEXT NOT NULL,
        UNIQUE(symbol, trade_date, provider)
    )""",
    """CREATE TABLE IF NOT EXISTS stock_industry_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        symbol TEXT NOT NULL,
        industry TEXT,
        industry_code TEXT,
        source TEXT NOT NULL,
        provider TEXT NOT NULL,
        as_of_date TEXT NOT NULL,
        raw_json TEXT,
        created_at TEXT NOT NULL,
        UNIQUE(symbol, provider, as_of_date)
    )""",
    """CREATE TABLE IF NOT EXISTS market_index_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        index_code TEXT NOT NULL,
        index_name TEXT NOT NULL,
        trade_date TEXT NOT NULL,
        close REAL,
        open REAL,
        high REAL,
        low REAL,
        volume REAL,
        amount REAL,
        change_pct REAL,
        source TEXT NOT NULL,
        provider TEXT NOT NULL,
        raw_json TEXT,
        created_at TEXT NOT NULL,
        UNIQUE(index_code, trade_date, provider)
    )""",
    """CREATE TABLE IF NOT EXISTS market_breadth_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trade_date TEXT NOT NULL,
        up_count INTEGER,
        flat_count INTEGER,
        down_count INTEGER,
        total_count INTEGER,
        source TEXT NOT NULL,
        provider TEXT NOT NULL,
        raw_json TEXT,
        created_at TEXT NOT NULL,
        UNIQUE(trade_date, provider)
    )""",
]


def main():
    db = sqlite3.connect(str(DB_PATH))
    c = db.cursor()
    for sql in TABLES:
        try:
            c.execute(sql)
            print(f"OK: {sql.split('(')[0].strip()}")
        except Exception as e:
            print(f"ERROR: {e}")
    db.commit()
    db.close()
    print("\nAll tables created.")


if __name__ == "__main__":
    main()
