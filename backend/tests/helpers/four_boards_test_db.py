"""four-boards 测试专用独立数据库 + 最小真实数据 fixture。

严格隔离生产数据库：
- 使用 pytest tmp_path 下的临时 SQLite 文件
- 通过 Base.metadata.create_all 建出所有 ORM 管理的表（含 daily_prices）
- 补建两张裸 SQL 表（valuation_snapshots_staging_v2、stock_industry_snapshots），
  这两张表在生产代码中以裸 SQL 访问、没有 ORM 模型，create_all 不会自动建
- 灌入覆盖四个板块、两个交易日的最小可复核数据
- 不读取也不写入 backend/stock_agent.db
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import Base
from app.models import (
    DailyPrice,
    Stock,
    StockScore,
    StockStatusHistory,
    TechnicalIndicator,
    TradeSignal,
    User,
    UserApiQuota,
)


# ============ 临时数据库 ============

def build_test_engine(tmp_path: Path) -> Engine:
    """在 pytest tmp_path 下建独立 SQLite 文件数据库，建出全部表。

    使用 StaticPool 让多连接共享同一内存句柄；但因为是文件 DB，
    即使不用 StaticPool 各连接也会指向同一文件，这里仍保留以稳妥。
    """
    db_path = tmp_path / "four_boards_test.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )

    # ORM 管理的表：依赖模型已注册到 Base.metadata
    Base.metadata.create_all(bind=engine)

    # 裸 SQL 表：生产 service 用 text() 直接访问、无 ORM 模型
    with engine.begin() as conn:
        conn.execute(text(
            """
            CREATE TABLE IF NOT EXISTS valuation_snapshots_staging_v2 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL,
                market TEXT NOT NULL,
                trade_date DATE NOT NULL,
                pe_ratio REAL,
                pb_ratio REAL,
                total_market_cap REAL,
                float_market_cap REAL,
                provider_used TEXT
            )
            """
        ))
        conn.execute(text(
            """
            CREATE TABLE IF NOT EXISTS stock_industry_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                industry TEXT,
                sector TEXT,
                as_of_date DATE
            )
            """
        ))

    tables = inspect(engine).get_table_names()
    assert "stocks" in tables, "stocks 表未建出"
    assert "daily_prices" in tables, "daily_prices 表未建出"
    assert "stock_scores" in tables, "stock_scores 表未建出"
    assert "valuation_snapshots_staging_v2" in tables, "valuation_snapshots_staging_v2 表未建出"
    assert "stock_industry_snapshots" in tables, "stock_industry_snapshots 表未建出"

    return engine


def build_session_factory(engine: Engine):
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)


# ============ 最小测试数据 ============

# 四个板块各一只样本，固定测试日期
# 设计要点：
#   - 600001：前收 10.00，今收 11.00 → 上涨 +10%（open 故意设 11.50，收阴但相对前收仍涨，证明涨跌不取 close>open）
#   - 000001：前收 20.00，今收 19.00 → 下跌 -5%
#   - 688001：前收 30.00，今收 30.00 → 平盘 0%
#   - 300001：只有今收、没有上一有效日 → NO_DATA / noDataCount
# 前一日为 2026-01-05，今日为 2026-01-06

PRICE_DAY_PREV = date(2026, 1, 5)
PRICE_DAY_TODAY = date(2026, 1, 6)

# (symbol, name, market, exchange, industry, sector, prev_close, today_open, today_close, turnover_rate)
SAMPLE_STOCKS: list[tuple[str, str, str, str, str, str, float | None, float, float, float | None]] = [
    ("600001", "上海样本", "A_SHARE", "SH", "银行", "金融", 10.00, 11.50, 11.00, 1.20),
    ("000001", "深圳样本", "A_SHARE", "SZ", "房地产", "地产", 20.00, 19.80, 19.00, 0.80),
    ("688001", "科创样本", "A_SHARE", "SH", "半导体", "科技", 30.00, 30.10, 30.00, 2.10),
    ("300001", "创业样本", "A_SHARE", "SZ", "医疗器械", "医疗", None, 40.00, 41.00, 1.55),
]


def seed_min_data(session: Session) -> dict[str, Any]:
    """灌入最小可复核数据，返回 stock_id 映射便于测试断言引用。"""
    symbol_to_id: dict[str, int] = {}

    # 用户 + 配额（service 不依赖，但部分 middleware 可能查）
    user = User(
        username="four_boards_tester",
        phone="13800000000",
        user_id="fb_tester",
        display_name="四板块测试账号",
        role="admin",
        password_hash="x",
    )
    session.add(user)
    session.flush()
    session.add(UserApiQuota(
        user_id=user.id,
        daily_report_limit=100,
        daily_backtest_limit=100,
        daily_search_limit=100,
        daily_pdf_limit=100,
        can_download_pdf=True,
        can_use_style_report=True,
    ))

    # 股票 + 两日行情
    for symbol, name, market, exchange, industry, sector, prev_close, today_open, today_close, turnover_rate in SAMPLE_STOCKS:
        stock = Stock(
            symbol=symbol, name=name, market=market, exchange=exchange,
            industry=industry, sector=sector, status="ACTIVE",
        )
        session.add(stock)
        session.flush()
        symbol_to_id[symbol] = stock.id

        if prev_close is not None:
            session.add(DailyPrice(
                stock_id=stock.id, trade_date=PRICE_DAY_PREV,
                open=prev_close, high=prev_close, low=prev_close, close=prev_close,
                pre_close=prev_close, volume=1000, turnover=10000, turnover_rate=0.5,
            ))
        session.add(DailyPrice(
            stock_id=stock.id, trade_date=PRICE_DAY_TODAY,
            open=today_open, high=today_open + 0.5, low=today_open - 0.5, close=today_close,
            pre_close=prev_close if prev_close is not None else today_open,
            volume=2000, turnover=20000, turnover_rate=turnover_rate,
        ))

    # 正式评分（real_calculated）+ 一条 demo 评分（应被排除）
    # 只给 600001、000001、688001 三只评分，300001 不评分
    for symbol, rating, total_score, reason in [
        ("600001", "BUY", 88.0, "基本面良好|估值合理"),
        ("000001", "REDUCE", 42.0, "风险升高|趋势转弱"),
        ("688001", "WATCH", 65.0, "数据质量受限|观察"),
    ]:
        session.add(StockScore(
            stock_id=symbol_to_id[symbol],
            score_date=PRICE_DAY_TODAY,
            total_score=total_score,
            quality_score=20.0, valuation_score=15.0, growth_score=10.0,
            trend_score=10.0, risk_score=5.0,
            rating=rating,
            score_source="real_calculated",
            reason_summary=reason,
        ))
    # demo 评分（应被排除）——灌到 300001（chinext）上，避免与 600001 的 real 评分撞唯一约束
    session.add(StockScore(
        stock_id=symbol_to_id["300001"],
        score_date=PRICE_DAY_TODAY,
        total_score=99.0,
        quality_score=30.0, valuation_score=20.0, growth_score=20.0,
        trend_score=20.0, risk_score=10.0,
        rating="BUY",
        score_source="quick_seed_demo",
        reason_summary="demo|应被排除",
    ))

    # 估值 staging（PE/PB 来自这张表，不来自 daily_prices）
    # 只给前三只估值，300001 不给（验证估值覆盖 < 1）
    for symbol, pe, pb in [
        ("600001", 12.5, 1.8),
        ("000001", 8.2, 1.1),
        ("688001", 45.0, 5.2),
    ]:
        session.execute(text(
            """
            INSERT INTO valuation_snapshots_staging_v2
                (code, market, trade_date, pe_ratio, pb_ratio, total_market_cap, float_market_cap, provider_used)
            VALUES (:code, 'A', :trade_date, :pe, :pb, 0, 0, 'test')
            """
        ), {"code": symbol, "trade_date": PRICE_DAY_TODAY.isoformat(), "pe": pe, "pb": pb})

    # 行业快照（stock_industry_snapshots，裸 SQL 表）
    for symbol, industry, sector in [
        ("600001", "银行", "金融"),
        ("000001", "房地产", "地产"),
        ("688001", "半导体", "科技"),
        ("300001", "医疗器械", "医疗"),
    ]:
        session.execute(text(
            """
            INSERT INTO stock_industry_snapshots (symbol, industry, sector, as_of_date)
            VALUES (:symbol, :industry, :sector, :as_of)
            """
        ), {"symbol": symbol, "industry": industry, "sector": sector, "as_of": PRICE_DAY_TODAY.isoformat()})

    session.commit()
    return {"user_id": user.id, "symbol_to_id": symbol_to_id}


# ============ 期望值（供测试断言引用） ============

# 每板块涨跌结构（基于上一有效 close，非 close>open）
EXPECTED_BREADTH = {
    "upCount": 1,        # 600001: 11.00 vs 10.00 → +10%
    "downCount": 1,      # 000001: 19.00 vs 20.00 → -5%
    "flatCount": 1,      # 688001: 30.00 vs 30.00 → 0
    "noDataCount": 1,    # 300001: 无前收
}

# PE 中位数期望（前三只有估值，按板块分配：600001=sh_main=12.5, 000001=sz_main=8.2, 688001=star=45.0）
EXPECTED_PE_BY_BOARD = {
    "sh_main": 12.5,     # 600001 单只
    "sz_main": 8.2,      # 000001 单只
    "star": 45.0,        # 688001 单只
    "chinext": None,     # 300001 无估值
}

# 评分来源期望：只有 real_calculated 计入，quick_seed_demo 排除
EXPECTED_TOP_PRIORITY_SH_MAIN_SYMBOL = "600001"  # 88 分，BUY
EXPECTED_DEMO_SCORE_EXCLUDED = True
