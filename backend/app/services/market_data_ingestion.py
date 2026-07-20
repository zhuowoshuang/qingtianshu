from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import math
from typing import Any, Iterable

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.services.data_provider.tushare_safe_client import safe_call_tushare_api


DEFAULT_MINIMUM_PRICE_COVERAGE = 0.98


@dataclass(frozen=True)
class BatchProviderResult:
    ok: bool
    daily_rows: list[dict[str, Any]]
    daily_basic_rows: list[dict[str, Any]]
    error: str | None = None
    retryable: bool = False
    provider_state: str = "ready"


def _records(data: Any) -> list[dict[str, Any]]:
    if data is None:
        return []
    if hasattr(data, "to_dict"):
        return [dict(row) for row in data.to_dict("records")]
    return [dict(row) for row in data]


def fetch_tushare_daily_batch(expected_session: date) -> BatchProviderResult:
    """Fetch one complete A-share session with two bounded provider calls."""
    trade_date = expected_session.strftime("%Y%m%d")
    daily = safe_call_tushare_api(
        "daily",
        trade_date=trade_date,
        fields="ts_code,trade_date,open,high,low,close,pre_close,change,pct_chg,vol,amount",
        source_mode="official",
        endpoint="api.tushare.pro",
    )
    if not daily.ok:
        retryable = bool(daily.quota_exhausted or daily.blocked_by_circuit or daily.empty)
        state = "waiting_provider" if retryable else "failed"
        return BatchProviderResult(
            ok=False,
            daily_rows=[],
            daily_basic_rows=[],
            error=daily.error,
            retryable=retryable,
            provider_state=state,
        )

    # Valuation is optional for the price coverage gate. One cross-sectional
    # request is attempted, but a quota failure never invalidates valid OHLCV.
    daily_basic = safe_call_tushare_api(
        "daily_basic",
        trade_date=trade_date,
        fields="ts_code,trade_date,turnover_rate,pe,pb,total_mv,dv_ratio",
        source_mode="official",
        endpoint="api.tushare.pro",
    )
    return BatchProviderResult(
        ok=True,
        daily_rows=_records(daily.data),
        daily_basic_rows=_records(daily_basic.data) if daily_basic.ok else [],
        error=None if daily_basic.ok else daily_basic.error,
        retryable=False,
        provider_state="ready" if daily_basic.ok else "ready_price_only",
    )


def _safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _parse_trade_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    text = str(value or "").strip().replace("-", "")
    if len(text) != 8 or not text.isdigit():
        return None
    try:
        return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
    except ValueError:
        return None


def _symbol(value: Any) -> str:
    return str(value or "").strip().upper().split(".", 1)[0]


def _valid_ohlc(row: dict[str, Any]) -> bool:
    values = {name: _safe_float(row.get(name)) for name in ("open", "high", "low", "close")}
    if any(value is None or value <= 0 for value in values.values()):
        return False
    assert all(value is not None for value in values.values())
    return values["high"] >= max(values["open"], values["close"]) and values["low"] <= min(
        values["open"], values["close"]
    )


def persist_tushare_daily_batch(
    db: Session,
    *,
    expected_session: date,
    daily_rows: Iterable[dict[str, Any]],
    daily_basic_rows: Iterable[dict[str, Any]] = (),
) -> dict[str, int]:
    """Validate and idempotently persist one Tushare cross-section."""
    stocks = (
        db.query(Stock)
        .filter(Stock.market == "A_SHARE", Stock.status == "ACTIVE")
        .all()
    )
    stock_map = {stock.symbol: stock for stock in stocks}
    basic_map = {
        _symbol(row.get("ts_code")): dict(row)
        for row in daily_basic_rows
        if _parse_trade_date(row.get("trade_date")) == expected_session
    }
    existing = {
        row.stock_id: row
        for row in db.query(DailyPrice)
        .filter(
            DailyPrice.trade_date == expected_session,
            DailyPrice.stock_id.in_([stock.id for stock in stocks]),
        )
        .all()
    }

    inserted = 0
    updated = 0
    invalid = 0
    unknown_or_out_of_scope = 0
    seen: set[int] = set()
    for source_row in daily_rows:
        row = dict(source_row)
        stock = stock_map.get(_symbol(row.get("ts_code")))
        if stock is None:
            unknown_or_out_of_scope += 1
            continue
        if stock.id in seen or _parse_trade_date(row.get("trade_date")) != expected_session or not _valid_ohlc(row):
            invalid += 1
            continue
        seen.add(stock.id)
        volume_lots = _safe_float(row.get("vol"))
        amount_thousand = _safe_float(row.get("amount"))
        if volume_lots is None or volume_lots < 0 or amount_thousand is None or amount_thousand < 0:
            invalid += 1
            continue
        basic = basic_map.get(stock.symbol, {})
        target = existing.get(stock.id)
        if target is None:
            target = DailyPrice(stock_id=stock.id, trade_date=expected_session)
            db.add(target)
            existing[stock.id] = target
            inserted += 1
        else:
            updated += 1

        target.open = _safe_float(row.get("open"))
        target.high = _safe_float(row.get("high"))
        target.low = _safe_float(row.get("low"))
        target.close = _safe_float(row.get("close"))
        target.pre_close = _safe_float(row.get("pre_close"))
        target.volume = volume_lots * 100.0
        target.turnover = amount_thousand * 1000.0
        if basic:
            target.turnover_rate = _safe_float(basic.get("turnover_rate"))
            target.pe = _safe_float(basic.get("pe"))
            target.pb = _safe_float(basic.get("pb"))
            total_mv = _safe_float(basic.get("total_mv"))
            target.market_cap = total_mv * 10_000.0 if total_mv is not None else None
            target.dividend_yield = _safe_float(basic.get("dv_ratio"))

    db.flush()
    return {
        "inserted": inserted,
        "updated": updated,
        "invalid": invalid,
        "unknown_or_out_of_scope": unknown_or_out_of_scope,
    }


def assess_a_share_price_coverage(
    db: Session,
    session_date: date,
    *,
    minimum_ratio: float = DEFAULT_MINIMUM_PRICE_COVERAGE,
) -> dict[str, int | float | bool]:
    if not 0 < minimum_ratio <= 1:
        raise ValueError("minimum_ratio must be within (0, 1]")
    eligible = int(
        db.query(func.count(Stock.id))
        .filter(Stock.market == "A_SHARE", Stock.status == "ACTIVE")
        .scalar()
        or 0
    )
    covered = int(
        db.query(func.count(func.distinct(DailyPrice.stock_id)))
        .join(Stock, Stock.id == DailyPrice.stock_id)
        .filter(
            Stock.market == "A_SHARE",
            Stock.status == "ACTIVE",
            DailyPrice.trade_date == session_date,
            DailyPrice.open.isnot(None),
            DailyPrice.close.isnot(None),
        )
        .scalar()
        or 0
    )
    ratio = round(covered / eligible, 6) if eligible else 0.0
    return {
        "covered": covered,
        "eligible": eligible,
        "ratio": ratio,
        "minimum_ratio": minimum_ratio,
        "ready": bool(eligible and ratio >= minimum_ratio),
    }
