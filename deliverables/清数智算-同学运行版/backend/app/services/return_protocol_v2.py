from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable

from sqlalchemy.orm import Session

from app.models.candidate import CandidateBatch, CandidateItem, HorizonScenario, RealizedOutcome
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.services.data_contracts import ResultStatus
from app.services.trading_calendar import target_dates

RETURN_PROTOCOL_VERSION = "v2"
SAMPLE_PROTOCOL_VERSION = "rolling_window_v2"
ENTRY_METHOD = "T_PLUS_1_OPEN"
MINIMUM_SAMPLE_SIZE = 30
V2_HORIZONS = ("NEXT_OPEN", "T+1_INTRADAY", "T+3", "T+5", "T+10")


def overnight_gap(close_t: float, open_t1: float) -> float:
    return open_t1 / close_t - 1


def executable_return(open_t1: float, exit_close: float) -> float:
    return exit_close / open_t1 - 1


def _percentile(values: list[float], ratio: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * ratio
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


def rolling_samples(db: Session, stock_id: int, research_date: date, horizon: str) -> dict:
    rows = db.query(DailyPrice).filter(
        DailyPrice.stock_id == stock_id,
        DailyPrice.trade_date < research_date,
    ).order_by(DailyPrice.trade_date).all()
    offset = {"NEXT_OPEN": 1, "T+1_INTRADAY": 1, "T+3": 3, "T+5": 5, "T+10": 10}[horizon]
    values: list[float] = []
    raw = max(0, len(rows) - offset)
    for index in range(raw):
        signal, entry, exit_row = rows[index], rows[index + 1], rows[index + offset]
        if not signal.close or not entry.open or not exit_row.close:
            continue
        values.append(
            overnight_gap(float(signal.close), float(entry.open))
            if horizon == "NEXT_OPEN"
            else executable_return(float(entry.open), float(exit_row.close))
        )
    valid = len(values)
    mature = valid >= MINIMUM_SAMPLE_SIZE
    return {
        "values": values,
        "sample_size": valid,
        "raw_window_count": raw,
        "valid_sample_count": valid,
        "overlapping_sample_count": max(0, valid - (valid // max(1, offset))),
        "independent_batch_count": 0,
        "sample_start": rows[0].trade_date if rows else None,
        "sample_end": rows[-1].trade_date if rows else None,
        "maturity_status": "mature" if mature else "insufficient",
        "return_p20": _percentile(values, .2) if mature else None,
        "return_p50": _percentile(values, .5) if mature else None,
        "return_p80": _percentile(values, .8) if mature else None,
        "up_ratio": sum(value > 0 for value in values) / valid if mature else None,
        "down_ratio": sum(value < 0 for value in values) / valid if mature else None,
    }


def build_outcome(db: Session, stock_id: int, signal_date: date, horizon: str, data_as_of: date) -> dict:
    targets = target_dates(db, signal_date)
    target = targets["T+1"] if horizon in {"NEXT_OPEN", "T+1_INTRADAY"} else targets[horizon]
    signal = db.query(DailyPrice).filter(DailyPrice.stock_id == stock_id, DailyPrice.trade_date == signal_date).first()
    entry = db.query(DailyPrice).filter(DailyPrice.stock_id == stock_id, DailyPrice.trade_date == targets["T+1"]).first()
    exit_row = db.query(DailyPrice).filter(DailyPrice.stock_id == stock_id, DailyPrice.trade_date == target).first()
    base = {
        "horizon": horizon, "entry_method": ENTRY_METHOD, "entry_date": targets["T+1"],
        "target_date": target, "exit_date": target, "data_as_of": data_as_of,
        "return_protocol_version": RETURN_PROTOCOL_VERSION,
        "sample_protocol_version": SAMPLE_PROTOCOL_VERSION, "comparable_to_v2": True,
        "calculation_generated_at": datetime.now(), "benchmark_return": None,
        "industry_return": None, "excess_return": None,
        "benchmark_method": "legacy_average_price_proxy_disabled",
        "benchmark_status": "unavailable", "industry_benchmark_status": "unavailable",
    }
    if target > data_as_of:
        return {**base, "entry_price": None, "exit_price": None, "actual_return": None,
                "result_status": ResultStatus.NOT_MATURED.value,
                "unavailable_reason": "target_trading_session_not_matured", "calculated_at": None}
    if signal is None or entry is None or exit_row is None or not signal.close or not entry.open or not exit_row.close:
        return {**base, "entry_price": float(entry.open) if entry and entry.open else None,
                "exit_price": float(exit_row.close) if exit_row and exit_row.close else None,
                "actual_return": None, "result_status": ResultStatus.PENDING_BACKFILL.value,
                "unavailable_reason": "required_daily_bar_missing", "calculated_at": None}
    value = overnight_gap(float(signal.close), float(entry.open)) if horizon == "NEXT_OPEN" else executable_return(float(entry.open), float(exit_row.close))
    return {**base, "entry_price": float(entry.open), "exit_price": float(exit_row.close),
            "actual_return": value, "result_status": ResultStatus.AVAILABLE.value,
            "unavailable_reason": None, "calculated_at": datetime.now()}


def upsert_v2_for_batch(db: Session, batch: CandidateBatch, *, data_as_of: date) -> dict[str, int]:
    created_scenarios = created_outcomes = 0
    for item in db.query(CandidateItem).filter(CandidateItem.batch_id == batch.id).all():
        stock = db.query(Stock).filter(Stock.symbol == item.symbol, Stock.market == "A_SHARE").first()
        if stock is None:
            continue
        for horizon in V2_HORIZONS:
            scenario = db.query(HorizonScenario).filter_by(
                candidate_item_id=item.id, horizon=horizon, return_protocol_version=RETURN_PROTOCOL_VERSION
            ).first()
            if scenario is None:
                sample = rolling_samples(db, stock.id, batch.research_date, horizon)
                values = sample.pop("values")
                scenario = HorizonScenario(
                    candidate_item_id=item.id, horizon=horizon, result_status="available" if sample["maturity_status"] == "mature" else "sample_insufficient",
                    scenario_status="available" if sample["maturity_status"] == "mature" else "sample_insufficient",
                    method_version="same_stock_rolling_window_v2", return_protocol_version=RETURN_PROTOCOL_VERSION,
                    sample_protocol_version=SAMPLE_PROTOCOL_VERSION, entry_method=ENTRY_METHOD, comparable_to_v2=True,
                    sample_type="same_stock_rolling_window", symbol_scope="single_symbol",
                    condition_definition="all valid historical rolling windows for the same stock before signal date; no condition matching",
                    minimum_required=MINIMUM_SAMPLE_SIZE, calculation_generated_at=datetime.now(), benchmark_method="legacy_average_price_proxy_disabled",
                    benchmark_status="unavailable", industry_benchmark_status="unavailable",
                    benchmark_outperform_ratio=None, industry_outperform_ratio=None, **sample,
                )
                db.add(scenario); created_scenarios += 1
            outcome = db.query(RealizedOutcome).filter_by(
                candidate_item_id=item.id, horizon=horizon, return_protocol_version=RETURN_PROTOCOL_VERSION
            ).first()
            if outcome is None:
                db.add(RealizedOutcome(candidate_item_id=item.id, **build_outcome(db, stock.id, batch.research_date, horizon, data_as_of)))
                created_outcomes += 1
    db.commit()
    return {"created_scenarios": created_scenarios, "created_outcomes": created_outcomes}
