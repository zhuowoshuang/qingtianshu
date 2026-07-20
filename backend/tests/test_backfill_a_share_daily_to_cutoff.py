from datetime import date
import sqlite3

from scripts.backfill_a_share_daily_to_cutoff import _parse_baostock_row, _parse_sina_row, _select_stocks


def _raw(
    *,
    trade_date: str = "2026-07-17",
    open_price: str = "10.00",
    high: str = "10.40",
    low: str = "9.90",
    close: str = "10.20",
) -> list[str]:
    return [
        trade_date,
        open_price,
        high,
        low,
        close,
        "9.95",
        "123400",
        "1250000.00",
        "0.31",
    ]


def test_parse_baostock_row_preserves_real_units_and_cutoff():
    result = _parse_baostock_row(
        7,
        _raw(),
        start=date(2026, 7, 16),
        cutoff=date(2026, 7, 17),
    )

    assert result == (
        7,
        "2026-07-17",
        10.0,
        10.4,
        9.9,
        10.2,
        123400.0,
        1250000.0,
        0.31,
    )


def test_parse_baostock_row_rejects_dates_after_cutoff():
    assert _parse_baostock_row(
        7,
        _raw(trade_date="2026-07-18"),
        start=date(2026, 7, 16),
        cutoff=date(2026, 7, 17),
    ) is None


def test_parse_baostock_row_rejects_invalid_ohlc():
    assert _parse_baostock_row(
        7,
        _raw(high="9.50"),
        start=date(2026, 7, 16),
        cutoff=date(2026, 7, 17),
    ) is None


def test_parse_baostock_row_keeps_missing_optional_metrics_as_none():
    raw = _raw()
    raw[7] = ""
    raw[8] = ""

    result = _parse_baostock_row(
        7,
        raw,
        start=date(2026, 7, 16),
        cutoff=date(2026, 7, 17),
    )

    assert result[7] is None
    assert result[8] is None


def test_parse_sina_row_preserves_bj_daily_bar_without_inventing_optional_metrics():
    result = _parse_sina_row(
        9,
        {
            "day": "2026-07-17",
            "open": "134.10",
            "high": "143.66",
            "low": "126.50",
            "close": "130.19",
            "volume": "24232",
        },
        start=date(2026, 7, 16),
        cutoff=date(2026, 7, 17),
    )

    assert result == (9, "2026-07-17", 134.1, 143.66, 126.5, 130.19, 24232.0, None, None)


def test_select_stocks_missing_only_skips_symbols_with_both_boundary_dates():
    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE stocks (id INTEGER PRIMARY KEY, symbol TEXT, exchange TEXT, market TEXT, status TEXT);
        CREATE TABLE daily_prices (stock_id INTEGER, trade_date TEXT);
        INSERT INTO stocks VALUES
          (1, '600000', 'SH', 'A_SHARE', 'ACTIVE'),
          (2, '000001', 'SZ', 'A_SHARE', 'ACTIVE'),
          (3, '920000', 'BJ', 'A_SHARE', 'ACTIVE'),
          (4, '00700', 'HK', 'HK', 'ACTIVE');
        INSERT INTO daily_prices VALUES
          (1, '2026-07-16'), (1, '2026-07-17'),
          (2, '2026-07-16');
        """
    )

    rows = _select_stocks(
        db,
        start=date(2026, 7, 16),
        cutoff=date(2026, 7, 17),
        limit=None,
        missing_only=True,
    )

    assert rows == [(2, "000001", "SZ"), (3, "920000", "BJ")]
