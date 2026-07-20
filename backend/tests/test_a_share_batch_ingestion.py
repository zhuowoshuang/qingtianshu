from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.services.market_data_ingestion import (
    assess_a_share_price_coverage,
    persist_tushare_daily_batch,
)


def _db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _row(symbol: str, close: float = 10.2) -> dict:
    suffix = "SH" if symbol.startswith("6") else "SZ"
    return {
        "ts_code": f"{symbol}.{suffix}",
        "trade_date": "20260717",
        "open": 10.0,
        "high": 10.4,
        "low": 9.9,
        "close": close,
        "pre_close": 9.95,
        "vol": 1234.0,
        "amount": 1250.0,
    }


def test_batch_persists_only_active_a_shares_with_normalized_units():
    db = _db()
    a_share = Stock(symbol="600000", name="浦发银行", market="A_SHARE", exchange="SH", status="ACTIVE")
    hk = Stock(symbol="00700", name="腾讯控股", market="HK", exchange="HK", status="ACTIVE")
    db.add_all([a_share, hk])
    db.commit()

    result = persist_tushare_daily_batch(
        db,
        expected_session=date(2026, 7, 17),
        daily_rows=[_row("600000"), {**_row("00700"), "ts_code": "00700.HK"}],
        daily_basic_rows=[
            {
                "ts_code": "600000.SH",
                "trade_date": "20260717",
                "turnover_rate": 0.31,
                "pe": 6.5,
                "pb": 0.61,
                "total_mv": 300000.0,
                "dv_ratio": 3.2,
            }
        ],
    )

    assert result["inserted"] == 1
    assert result["unknown_or_out_of_scope"] == 1
    price = db.query(DailyPrice).one()
    assert price.stock_id == a_share.id
    assert price.volume == 123_400.0  # Tushare vol is in lots of 100 shares.
    assert price.turnover == 1_250_000.0  # Tushare amount is thousand CNY.
    assert price.market_cap == 3_000_000_000.0  # total_mv is ten-thousand CNY.
    assert price.pe == 6.5
    assert price.pb == 0.61


def test_batch_upsert_is_idempotent_and_updates_same_session():
    db = _db()
    db.add(Stock(symbol="600000", name="浦发银行", market="A_SHARE", exchange="SH", status="ACTIVE"))
    db.commit()

    first = persist_tushare_daily_batch(db, expected_session=date(2026, 7, 17), daily_rows=[_row("600000")])
    second = persist_tushare_daily_batch(
        db,
        expected_session=date(2026, 7, 17),
        daily_rows=[_row("600000", close=10.3)],
    )

    assert first["inserted"] == 1
    assert second["updated"] == 1
    assert db.query(DailyPrice).count() == 1
    assert db.query(DailyPrice).one().close == 10.3


def test_coverage_gate_requires_98_percent_of_active_a_share_universe():
    db = _db()
    stocks = [
        Stock(symbol=f"{600000 + index:06d}", name=f"股票{index}", market="A_SHARE", exchange="SH", status="ACTIVE")
        for index in range(100)
    ]
    db.add_all(stocks)
    db.commit()
    for stock in stocks[:97]:
        db.add(
            DailyPrice(
                stock_id=stock.id,
                trade_date=date(2026, 7, 17),
                open=10,
                high=10.2,
                low=9.8,
                close=10.1,
                volume=1000,
                turnover=10000,
            )
        )
    db.commit()

    below = assess_a_share_price_coverage(db, date(2026, 7, 17), minimum_ratio=0.98)
    for stock in stocks[97:98]:
        db.add(
            DailyPrice(
                stock_id=stock.id,
                trade_date=date(2026, 7, 17),
                open=10,
                high=10.2,
                low=9.8,
                close=10.1,
                volume=1000,
                turnover=10000,
            )
        )
    db.commit()
    ready = assess_a_share_price_coverage(db, date(2026, 7, 17), minimum_ratio=0.98)

    assert below == {"covered": 97, "eligible": 100, "ratio": 0.97, "minimum_ratio": 0.98, "ready": False}
    assert ready["ratio"] == 0.98
    assert ready["ready"] is True


def test_invalid_ohlc_row_is_rejected_instead_of_written_as_zero():
    db = _db()
    db.add(Stock(symbol="600000", name="浦发银行", market="A_SHARE", exchange="SH", status="ACTIVE"))
    db.commit()
    invalid = _row("600000")
    invalid["high"] = 9.0

    result = persist_tushare_daily_batch(db, expected_session=date(2026, 7, 17), daily_rows=[invalid])

    assert result["invalid"] == 1
    assert db.query(DailyPrice).count() == 0
