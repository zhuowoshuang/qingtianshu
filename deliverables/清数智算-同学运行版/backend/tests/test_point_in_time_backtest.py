from datetime import date, datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.daily_price import DailyPrice
from app.models.financial_metric import FinancialMetric
from app.models.stock import Stock
from app.models.technical_indicator import TechnicalIndicator
from app.services import backtest as backtest_service
from app.services.scoring import _latest_financial_for_stock


def _db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_financial_row_is_not_visible_before_available_at():
    db = _db()
    stock = Stock(symbol="600000", name="浦发银行", market="A_SHARE", exchange="SH", status="ACTIVE")
    db.add(stock)
    db.flush()
    db.add_all([
        FinancialMetric(
            stock_id=stock.id,
            report_period="2024Q4",
            period_end=date(2024, 12, 31),
            available_at=datetime(2025, 4, 30, 9),
            availability_confidence="collected",
            provider="test",
            data_version="v1",
        ),
        FinancialMetric(
            stock_id=stock.id,
            report_period="2024Q3",
            period_end=date(2024, 9, 30),
            announcement_date=date(2024, 10, 30),
            available_at=datetime(2024, 10, 30, 9),
            availability_confidence="reported",
            provider="test",
            data_version="v0",
        ),
    ])
    db.commit()

    selected = _latest_financial_for_stock(db, stock.id, date(2025, 1, 15))
    assert selected is not None
    assert selected.report_period == "2024Q3"


def test_backtest_executes_signal_on_next_bar_open(monkeypatch):
    db = _db()
    stock = Stock(symbol="600000", name="浦发银行", market="A_SHARE", exchange="SH", status="ACTIVE")
    benchmark = Stock(symbol="600001", name="基准样本", market="A_SHARE", exchange="SH", status="ACTIVE")
    db.add_all([stock, benchmark])
    db.flush()
    start = date(2025, 1, 2)
    for index in range(15):
        trade_date = start + timedelta(days=index)
        db.add(DailyPrice(
            stock_id=stock.id,
            trade_date=trade_date,
            open=100 + index,
            high=102 + index,
            low=99 + index,
            close=101 + index,
            volume=1_000_000,
        ))
        db.add(DailyPrice(
            stock_id=benchmark.id,
            trade_date=trade_date,
            open=50 + index,
            high=51 + index,
            low=49 + index,
            close=50 + index,
            volume=1_000_000,
        ))
    db.add(TechnicalIndicator(stock_id=stock.id, trade_date=start, ma20=100))
    db.commit()

    monkeypatch.setattr(
        backtest_service,
        "_score_selected_stock",
        lambda *_args, **_kwargs: {
            "quality": 30,
            "valuation": 20,
            "growth": 20,
            "trend": 20,
            "risk": 10,
            "weighted_score": 100,
            "trend_details": [],
        },
    )

    result = backtest_service.run_backtest(
        db,
        strategy="qingshu_1_short",
        market="A_SHARE",
        start_date=start.isoformat(),
        end_date=(start + timedelta(days=14)).isoformat(),
        stock_code=stock.symbol,
    )

    buy = next(item for item in result["trade_log"] if item["action"] == "BUY")
    assert buy["signal_date"] == start.isoformat()
    assert buy["date"] == (start + timedelta(days=1)).isoformat()
    assert buy["price"] == round(101 * (1 + backtest_service.SLIPPAGE_RATE), 2)
    assert result["method_version"] == backtest_service.BACKTEST_METHOD_VERSION
