from __future__ import annotations

from datetime import date

import pytest

from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.services.dashboard_cockpit import compute_short_rankings


def _add_stock(db_session, symbol: str, name: str, closes: list[float], dates: list[date]) -> None:
    stock = Stock(
        symbol=symbol,
        name=name,
        market="A_SHARE",
        exchange="SZ",
        industry="测试行业",
        status="ACTIVE",
    )
    db_session.add(stock)
    db_session.flush()

    for trade_date, close in zip(dates, closes, strict=True):
        db_session.add(
            DailyPrice(
                stock_id=stock.id,
                trade_date=trade_date,
                open=close,
                high=close,
                low=close,
                close=close,
                pre_close=close,
                volume=1000,
                turnover=1000,
            )
        )

    db_session.commit()


@pytest.fixture
def rankings(db_session):
    regular_dates = [
        date(2026, 7, 7),
        date(2026, 7, 6),
        date(2026, 7, 3),
        date(2026, 7, 2),
        date(2026, 7, 1),
        date(2026, 6, 30),
    ]
    gap_dates = [
        date(2026, 7, 7),
        date(2026, 7, 6),
        date(2026, 6, 20),
        date(2026, 6, 19),
        date(2026, 6, 18),
        date(2026, 6, 17),
    ]

    _add_stock(db_session, "000001", "正常上涨", [12.0, 11.5, 11.0, 10.5, 10.2, 10.0], regular_dates)
    _add_stock(db_session, "000002", "正常下跌", [10.0, 10.4, 10.8, 11.2, 11.6, 12.0], regular_dates)
    _add_stock(db_session, "000003", "极端波动", [15.0, 10.0, 10.0, 10.0, 10.0, 10.0], regular_dates)
    _add_stock(db_session, "000004", "价格无效", [0.0, 10.0, 10.0, 10.0, 10.0, 10.0], regular_dates)
    _add_stock(db_session, "000005", "低价起点", [1.2, 1.1, 1.0, 0.8, 0.8, 0.8], regular_dates)
    _add_stock(db_session, "000006", "低价终点", [0.9, 1.0, 1.1, 1.2, 1.3, 1.4], regular_dates)
    _add_stock(db_session, "000007", "交易日断裂", [10.5, 10.4, 10.3, 10.2, 10.1, 10.0], gap_dates)
    _add_stock(db_session, "000008", "样本不足", [10.0, 10.1, 10.2], regular_dates[:3])

    return compute_short_rankings(db_session)


def test_gainers_and_losers_keep_sign_direction(rankings):
    for item in rankings["gainers3d"] + rankings["gainers5d"]:
        assert item["changePct"] > 0
    for item in rankings["losers3d"] + rankings["losers5d"]:
        assert item["changePct"] < 0


def test_trading_day_windows_use_required_bar_count(rankings):
    for item in rankings["gainers3d"] + rankings["losers3d"]:
        assert item["price_count"] == 4
        assert item["window"] == "3_trading_days"
    for item in rankings["gainers5d"] + rankings["losers5d"]:
        assert item["price_count"] == 6
        assert item["window"] == "5_trading_days"


def test_abnormal_samples_are_filtered_from_default_rankings(rankings):
    ranked_symbols = {
        item["symbol"]
        for key in ("gainers3d", "losers3d", "gainers5d", "losers5d")
        for item in rankings[key]
    }

    for symbol in ("000003", "000004", "000005", "000006", "000007", "000008"):
        assert symbol not in ranked_symbols

    for key in ("gainers3d", "losers3d", "gainers5d", "losers5d"):
        for item in rankings[key]:
            assert abs(item["changePct"]) <= 30


def test_abnormal_reasons_and_count(rankings):
    abnormal = rankings["abnormal"]
    tags = {(item["symbol"], item["window"], item["abnormalReason"]) for item in abnormal}

    expected = {
        ("000003", "3_trading_days", "极端波动待核验"),
        ("000003", "5_trading_days", "极端波动待核验"),
        ("000004", "3_trading_days", "价格无效"),
        ("000004", "5_trading_days", "价格无效"),
        ("000005", "3_trading_days", "低价异常"),
        ("000005", "5_trading_days", "低价异常"),
        ("000006", "3_trading_days", "低价异常"),
        ("000006", "5_trading_days", "低价异常"),
        ("000007", "3_trading_days", "交易日间隔异常"),
        ("000007", "5_trading_days", "交易日间隔异常"),
        ("000008", "3_trading_days", "交易日数量不足"),
        ("000008", "5_trading_days", "交易日数量不足"),
    }

    assert expected.issubset(tags)
    assert rankings["meta"]["filteredAbnormalCount"] == len(abnormal) == 12


def test_meta_contract(rankings):
    meta = rankings["meta"]
    assert meta["windowMode"] == "trading_days"
    assert meta["abnormalThresholdPct"] == 30
    assert meta["minStartClose"] == 1
    assert meta["maxGapDays"] == 10
    assert meta["asOfDate"] == "2026-07-07"
