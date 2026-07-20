"""Round 3A daily candidate loop.

The service deliberately uses existing daily prices and score records. It does
not infer probabilities from scores and never fabricates missing outcomes.
"""
from __future__ import annotations

from datetime import date, datetime, time
from math import floor
import os
from statistics import mean
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.candidate import CandidateBatch, CandidateItem, HorizonScenario, RealizedOutcome
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.stock_score import StockScore

HORIZONS = (3, 5, 10)
NEXT_OPEN_HORIZON = "NEXT_OPEN"
OFFICIAL_REPLAY_START = date(2026, 7, 10)
STRATEGY_VERSION = "open_gap_rules_v1"
MIN_LIQUIDITY_PERCENTILE = 0.20
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
CLOSE_DATA_READY_AT = time(15, 10)

# V1 qualification gate.  These are policy settings, not fitted parameters.
OPEN_GAP_CANDIDATE_GATE = {
    "minimum_sample_size": 30,
    "minimum_p50": 0.0,
    "minimum_positive_ratio": 0.50,
    "require_p80_positive": False,
    "reject_all_negative_quantiles": True,
}
FINAL_SCORE_WEIGHTS = {"structure": 0.55, "historical": 0.25, "liquidity": 0.10, "sector": 0.10}


def _environment_mode() -> str:
    return os.getenv("APP_ENV", "production").lower()


def _data_nature_for_environment() -> str:
    return "synthetic_fixture" if _environment_mode() in {"isolated_acceptance", "test", "staging"} else "real_market"


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * percentile
    low = floor(index)
    high = min(low + 1, len(ordered) - 1)
    weight = index - low
    return ordered[low] + (ordered[high] - ordered[low]) * weight


def _recent_prices(db: Session, stock_ids: list[int], as_of: date, limit: int = 20) -> dict[int, list[dict[str, Any]]]:
    if not stock_ids:
        return {}
    ranked = (
        select(
            DailyPrice.stock_id,
            DailyPrice.trade_date,
            DailyPrice.open,
            DailyPrice.high,
            DailyPrice.low,
            DailyPrice.close,
            DailyPrice.volume,
            DailyPrice.turnover,
            func.row_number().over(
                partition_by=DailyPrice.stock_id,
                order_by=DailyPrice.trade_date.desc(),
            ).label("rn"),
        )
        .where(DailyPrice.stock_id.in_(stock_ids), DailyPrice.trade_date <= as_of)
        .subquery()
    )
    rows = db.execute(select(ranked).where(ranked.c.rn <= limit)).mappings().all()
    result: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        result.setdefault(row["stock_id"], []).append(dict(row))
    for values in result.values():
        values.sort(key=lambda item: item["trade_date"])
    return result


def _all_prices(db: Session, stock_id: int, before_or_on: date | None = None) -> list[DailyPrice]:
    query = db.query(DailyPrice).filter(DailyPrice.stock_id == stock_id)
    if before_or_on is not None:
        query = query.filter(DailyPrice.trade_date <= before_or_on)
    return query.order_by(DailyPrice.trade_date.asc()).all()


def _peer_return(db: Session, stock: Stock, entry_date: date, exit_date: date) -> tuple[float | None, float | None]:
    # Cross-sectional average price levels are not an investable benchmark.
    # Keep benchmark fields unavailable until a traceable index or a formally
    # versioned equal-weight basket is introduced.
    return None, None


def _latest_data_date(db: Session, stock_ids: list[int], as_of: date) -> date | None:
    return db.query(func.max(DailyPrice.trade_date)).filter(
        DailyPrice.stock_id.in_(stock_ids), DailyPrice.trade_date <= as_of
    ).scalar()


def _score_date(db: Session, research_date: date) -> date | None:
    return db.query(func.max(StockScore.score_date)).filter(
        StockScore.score_date <= research_date,
        StockScore.score_source == "real_calculated",
    ).scalar()


def _a_share_trade_dates(db: Session, through: date) -> list[date]:
    from app.services.trading_calendar import open_sessions
    return open_sessions(db, through=through)


def _next_target_open_date(expected_signal_date: date, now_shanghai: datetime, confirmed_dates: list[date]) -> date | None:
    """Return the next known session, or today's still-open session.

    A future stored bar is a confirmed trading session.  During a live
    pre-close request we may also target today's session when it is later than
    the last complete close; this does not claim that today's daily bar is
    complete.
    """
    future = next((value for value in confirmed_dates if value > expected_signal_date), None)
    if future:
        return future
    return None


def _candidate_rows(db: Session, research_date: date) -> tuple[date | None, list[dict[str, Any]], str | None]:
    score_date = _score_date(db, research_date)
    if not score_date:
        return None, [], None
    scores = db.query(StockScore, Stock).join(Stock, Stock.id == StockScore.stock_id).filter(
        Stock.market == "A_SHARE",
        Stock.status == "ACTIVE",
        StockScore.score_date == score_date,
        StockScore.score_source == "real_calculated",
    ).all()
    prices = _recent_prices(db, [stock.id for _, stock in scores], research_date)
    rows: list[dict[str, Any]] = []
    for score, stock in scores:
        bars = prices.get(stock.id, [])
        valid = [bar for bar in bars if bar.get("close") is not None and bar.get("close") > 0]
        if len(valid) < 5:
            continue
        amounts = [
            float(bar.get("turnover") or ((bar.get("close") or 0) * (bar.get("volume") or 0)))
            for bar in valid
        ]
        amounts = [amount for amount in amounts if amount > 0]
        if not amounts:
            continue
        closes = [float(bar["close"]) for bar in valid]
        trend = (closes[-1] / closes[0] - 1) if closes[0] else 0
        close_3d_return = (closes[-1] / closes[-3] - 1) if len(closes) >= 3 and closes[-3] else None
        recent_three = valid[-3:]
        recent_three_dates = [bar["trade_date"].isoformat() for bar in recent_three]
        recent_three_closes = [float(bar["close"]) for bar in recent_three]
        upward_steps = sum(
            right > left for left, right in zip(recent_three_closes, recent_three_closes[1:])
        )
        # This is an auditable ranking component, not a predicted return.  The
        # score only reflects the persisted three-close structure at the
        # signal-date cut-off.
        close_structure_score = round(
            50 + upward_steps * 20 + max(-10, min(10, (close_3d_return or 0) * 100)), 2
        )
        if upward_steps == 2:
            close_structure_summary = "近三个完整交易日收盘价连续走高。"
        elif (close_3d_return or 0) > 0:
            close_structure_summary = "近三个完整交易日收盘价整体走高，但中间存在回撤。"
        else:
            close_structure_summary = "近三个完整交易日收盘结构偏弱，仍需结合成交与流动性复核。"
        rows.append({
            "stock": stock,
            "score": score,
            "bars": valid,
            "avg_amount": mean(amounts),
            "trend": trend,
            "close_3d_return": close_3d_return,
            "recent_three_trading_dates": recent_three_dates,
            "recent_three_closes": recent_three_closes,
            "close_structure_score": close_structure_score,
            "close_structure_summary": close_structure_summary,
            "volatility": (max(closes) / min(closes) - 1) if min(closes) else None,
        })
    if not rows:
        return score_date, [], _latest_data_date(db, [stock.id for _, stock in scores], research_date)
    amount_values = [row["avg_amount"] for row in rows]
    for row in rows:
        row["liquidity_percentile"] = sum(value <= row["avg_amount"] for value in amount_values) / len(amount_values)
        trend_component = max(-10, min(10, row["trend"] * 100))
        row["open_gap_strength_score"] = round(
            row["close_structure_score"] * 0.60
            + row["liquidity_percentile"] * 25
            + (trend_component + 10) * 0.75,
            2,
        )
    rows = [row for row in rows if row["liquidity_percentile"] >= MIN_LIQUIDITY_PERCENTILE]
    rows.sort(key=lambda row: (row["open_gap_strength_score"], row["close_3d_return"] if row["close_3d_return"] is not None else -999, row["avg_amount"]), reverse=True)
    return score_date, rows, _latest_data_date(db, [row["stock"].id for row in rows], research_date)


def _select_portfolio(rows: list[dict[str, Any]], portfolio_mode: str) -> list[dict[str, Any]]:
    if portfolio_mode not in {"concentrated", "diversified"}:
        raise ValueError("portfolio_mode must be concentrated or diversified")
    selected: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    sectors = {}
    for row in rows:
        sector = row["stock"].sector or row["stock"].industry or "未分类"
        row["sector_value"] = sector
        sectors.setdefault(sector, []).append(row)
    if portfolio_mode == "concentrated":
        for row in rows:
            sector = row["sector_value"]
            if counts.get(sector, 0) < 4 and len(selected) < 4:
                selected.append(row); counts[sector] = counts.get(sector, 0) + 1
        for row in rows:
            if row not in selected and len(selected) < 5:
                selected.append(row); break
    else:
        for row in rows:
            sector = row["sector_value"]
            if counts.get(sector, 0) >= 2:
                continue
            if len({item["sector_value"] for item in selected}) < 3 or sector not in {item["sector_value"] for item in selected}:
                selected.append(row); counts[sector] = counts.get(sector, 0) + 1
            if len(selected) >= 5:
                break
        for row in rows:
            if row not in selected and counts.get(row["sector_value"], 0) < 2 and len(selected) < 5:
                selected.append(row); counts[row["sector_value"]] = counts.get(row["sector_value"], 0) + 1
    return selected[:5]


def _scenario_for_item(db: Session, item: CandidateItem, stock: Stock, research_date: date, horizon: int) -> dict[str, Any]:
    prices = _all_prices(db, stock.id)
    samples: list[float] = []
    benchmark_samples: list[tuple[float, float | None, float | None]] = []
    sample_dates: list[date] = []
    for index, entry in enumerate(prices):
        if entry.trade_date >= research_date or index + horizon >= len(prices):
            continue
        exit_bar = prices[index + horizon]
        if entry.close in (None, 0) or exit_bar.close is None:
            continue
        samples.append(float(exit_bar.close / entry.close - 1))
        benchmark_return, industry_return = _peer_return(db, stock, entry.trade_date, exit_bar.trade_date)
        benchmark_samples.append((samples[-1], benchmark_return, industry_return))
        sample_dates.append(entry.trade_date)
    samples.sort()
    enough = len(samples) >= 30
    # A distribution with fewer than 30 historical observations is explicitly
    # not a scenario estimate.  Keep every distribution statistic empty rather
    # than allowing the UI to turn a handful of observations into a probability.
    result = {
        "sample_size": len(samples),
        "return_p20": _percentile(samples, 0.2) if enough else None,
        "return_p50": _percentile(samples, 0.5) if enough else None,
        "return_p80": _percentile(samples, 0.8) if enough else None,
        "up_ratio": sum(value > 0 for value in samples) / len(samples) if enough else None,
        "down_ratio": sum(value < 0 for value in samples) / len(samples) if enough else None,
        "benchmark_outperform_ratio": sum(value > benchmark for value, benchmark, _ in benchmark_samples if benchmark is not None) / len([1 for _, benchmark, _ in benchmark_samples if benchmark is not None]) if enough and any(benchmark is not None for _, benchmark, _ in benchmark_samples) else None,
        "industry_outperform_ratio": sum(value > industry for value, _, industry in benchmark_samples if industry is not None) / len([1 for _, _, industry in benchmark_samples if industry is not None]) if enough and any(industry is not None for _, _, industry in benchmark_samples) else None,
        "sample_start": min(sample_dates) if sample_dates else None,
        "sample_end": max(sample_dates) if sample_dates else None,
        "result_status": "available" if enough else "sample_insufficient",
    }
    return result


def _realized_for_item(db: Session, item: CandidateItem, stock: Stock, research_date: date, horizon: int) -> dict[str, Any]:
    prices = [bar for bar in _all_prices(db, stock.id) if bar.trade_date > research_date]
    # prices[0] is T+1.  For a T+3 outcome the exit must be T+3 close, i.e.
    # index 2, not index 3.  Keeping this separate from close-to-close
    # observation returns prevents a one-day execution-label mismatch.
    exit_index = horizon - 1
    if not prices or prices[0].open in (None, 0) or len(prices) <= exit_index:
        return {"entry_method": "T+1_open", "result_status": "pending", "entry_price": None, "exit_price": None, "actual_return": None, "benchmark_return": None, "industry_return": None}
    entry = prices[0]
    exit_bar = prices[exit_index]
    if exit_bar.close is None:
        return {"entry_method": "T+1_open", "result_status": "pending", "entry_price": float(entry.open), "exit_price": None, "actual_return": None, "benchmark_return": None, "industry_return": None}
    benchmark_return, industry_return = _peer_return(db, stock, entry.trade_date, exit_bar.trade_date)
    return {"entry_method": "T+1_open", "result_status": "available", "entry_price": float(entry.open), "exit_price": float(exit_bar.close), "actual_return": float(exit_bar.close / entry.open - 1), "benchmark_return": benchmark_return, "industry_return": industry_return}


def _next_open_scenario(db: Session, stock: Stock, research_date: date) -> dict[str, Any]:
    """Point-in-time official pre-close to next-open distribution.

    DailyPrice does not carry adjustment factors or corporate-action status.
    We therefore accept only a same-series official ``pre_close`` and reject
    fallback samples rather than silently mixing price bases.
    """
    values: list[float] = []
    dates: list[date] = []
    excluded = 0
    sample_rows: list[dict[str, Any]] = []
    prices = _all_prices(db, stock.id)
    for index, bar in enumerate(prices[:-1]):
        next_bar = prices[index + 1]
        if bar.trade_date >= research_date:
            continue
        if next_bar.pre_close in (None, 0) or next_bar.open in (None, 0):
            excluded += 1
            continue
        # A stored next row must be the next persisted session; gaps make the
        # relationship unverifiable in the absence of a trading calendar.
        if next_bar.trade_date <= bar.trade_date:
            excluded += 1
            continue
        value = float(next_bar.open / next_bar.pre_close - 1)
        if abs(value) > 0.30:
            excluded += 1
            continue
        values.append(value); dates.append(bar.trade_date)
        sample_rows.append({"sample_signal_date": bar.trade_date.isoformat(), "sample_target_open_date": next_bar.trade_date.isoformat(), "signal_close": bar.close, "target_pre_close": next_bar.pre_close, "target_open": next_bar.open, "next_open_gap_return": value, "is_positive": value > 0})
    enough = len(values) >= 30
    p20, p50, p80 = (_percentile(values, .2), _percentile(values, .5), _percentile(values, .8)) if enough else (None, None, None)
    positive_ratio = sum(value > 0 for value in values) / len(values) if enough else None
    qualification = "qualified_candidate" if enough and p50 is not None and p50 > OPEN_GAP_CANDIDATE_GATE["minimum_p50"] and positive_ratio is not None and positive_ratio >= OPEN_GAP_CANDIDATE_GATE["minimum_positive_ratio"] else ("sample_insufficient" if not enough else "observation_only")
    return {"sample_size": len(values), "return_p20": p20, "return_p50": p50, "return_p80": p80, "up_ratio": positive_ratio, "down_ratio": sum(value < 0 for value in values) / len(values) if enough else None, "benchmark_outperform_ratio": None, "industry_outperform_ratio": None, "sample_start": min(dates) if dates else None, "sample_end": max(dates) if dates else None, "result_status": "available" if enough else "sample_insufficient", "qualification_status": qualification, "price_audit": {"price_basis": "raw_official", "open_source": "daily_prices.open", "pre_close_source": "daily_prices.pre_close", "adjustment_basis": "unverified_no_adjustment_factor", "exclusion_rules": ["missing_official_pre_close", "missing_open", "non_continuous_session", "absolute_gap_over_30pct"], "valid_sample_count": len(values), "excluded_sample_count": excluded, "sample_preview": sample_rows[:20]}}


def _next_open_outcome(db: Session, stock: Stock, research_date: date) -> dict[str, Any]:
    prices = _all_prices(db, stock.id)
    signal = next((bar for bar in prices if bar.trade_date == research_date), None)
    next_bar = next((bar for bar in prices if bar.trade_date > research_date), None)
    if not signal or not next_bar or signal.close in (None, 0) or next_bar.open in (None, 0):
        return {"entry_method": "close_to_next_open", "result_status": "pending", "entry_price": None, "exit_price": None, "actual_return": None, "benchmark_return": None, "industry_return": None}
    return {"entry_method": "close_to_next_open", "result_status": "available", "entry_price": float(signal.close), "exit_price": float(next_bar.open), "actual_return": float(next_bar.open / signal.close - 1), "benchmark_return": None, "industry_return": None}


def _serialize_batch(db: Session, batch: CandidateBatch) -> dict[str, Any]:
    items = db.query(CandidateItem).filter(CandidateItem.batch_id == batch.id).order_by(CandidateItem.rank).all()
    output = []
    for item in items:
        stock = db.query(Stock).filter(Stock.symbol == item.symbol).first()
        scenarios = db.query(HorizonScenario).filter(
            HorizonScenario.candidate_item_id == item.id,
            HorizonScenario.return_protocol_version == "v2",
        ).order_by(HorizonScenario.horizon).all()
        outcomes = db.query(RealizedOutcome).filter(
            RealizedOutcome.candidate_item_id == item.id,
            RealizedOutcome.return_protocol_version == "v2",
        ).order_by(RealizedOutcome.horizon).all()
        output.append({
            "id": item.id, "symbol": item.symbol, "name": stock.name if stock else item.symbol,
            "sector": item.sector, "rank": item.rank, "role": item.role, "total_score": item.total_score,
            "factor_breakdown": item.factor_breakdown, "positive_reasons": item.positive_reasons or [],
            "risk_reasons": item.risk_reasons or [], "avg_amount_20d": item.avg_amount_20d,
            "liquidity_percentile_20d": item.liquidity_percentile_20d, "calculation_mode": item.calculation_mode,
            "data_status": item.data_status, "detail": item.detail_json or {},
            "source": item.source, "qualification_status": item.qualification_status,
            "scenarios": [{"horizon": s.horizon, "sample_size": s.sample_size, "return_p20": s.return_p20, "return_p50": s.return_p50, "return_p80": s.return_p80, "up_ratio": s.up_ratio, "down_ratio": s.down_ratio, "benchmark_outperform_ratio": s.benchmark_outperform_ratio, "industry_outperform_ratio": s.industry_outperform_ratio, "sample_start": s.sample_start, "sample_end": s.sample_end, "result_status": s.result_status, "sample_type": s.sample_type, "raw_window_count": s.raw_window_count, "valid_sample_count": s.valid_sample_count, "overlapping_sample_count": s.overlapping_sample_count, "independent_batch_count": s.independent_batch_count, "minimum_required": s.minimum_required, "maturity_status": s.maturity_status, "return_protocol_version": s.return_protocol_version, "sample_protocol_version": s.sample_protocol_version, "entry_method": s.entry_method, "benchmark_status": s.benchmark_status, "industry_benchmark_status": s.industry_benchmark_status} for s in scenarios],
            "realized_outcomes": [{"horizon": o.horizon, "entry_method": o.entry_method, "entry_date": o.entry_date, "target_date": o.target_date, "exit_date": o.exit_date, "entry_price": o.entry_price, "exit_price": o.exit_price, "actual_return": o.actual_return, "benchmark_return": o.benchmark_return if o.benchmark_status != "unavailable" else None, "industry_return": o.industry_return if o.industry_benchmark_status != "unavailable" else None, "result_status": o.result_status, "data_as_of": o.data_as_of, "unavailable_reason": o.unavailable_reason, "return_protocol_version": o.return_protocol_version, "sample_protocol_version": o.sample_protocol_version, "comparable_to_v2": o.comparable_to_v2, "benchmark_status": o.benchmark_status, "industry_benchmark_status": o.industry_benchmark_status} for o in outcomes],
        })
    return {"id": batch.id, "research_date": batch.research_date, "generated_at": batch.generated_at, "data_as_of": batch.data_as_of, "batch_type": batch.batch_type, "strategy_version": batch.strategy_version, "portfolio_mode": batch.portfolio_mode, "status": batch.status, "reason": batch.reason, "candidate_count": batch.candidate_count if batch.candidate_count is not None else len(output), "failure_reason": batch.failure_reason, "source_scope": batch.source_scope, "environment_mode": batch.environment_mode, "data_nature": batch.data_nature, "data_source_name": batch.data_source_name, "is_test_sample": batch.data_nature != "real_market", "items": output}


def generate_candidate_batch(
    db: Session,
    research_date: date,
    portfolio_mode: str = "concentrated",
    force: bool = False,
    batch_type: str | None = None,
) -> dict[str, Any]:
    environment_mode = _environment_mode()
    data_nature = _data_nature_for_environment()
    existing = db.query(CandidateBatch).filter(
        CandidateBatch.research_date == research_date,
        CandidateBatch.portfolio_mode == portfolio_mode,
        CandidateBatch.strategy_version == STRATEGY_VERSION,
        CandidateBatch.environment_mode == environment_mode,
        CandidateBatch.data_nature == data_nature,
    ).order_by(CandidateBatch.id.desc()).first()
    # Persisted candidate evidence is immutable. ``force`` is retained only
    # for API compatibility and never creates a second official identity.
    if existing:
        return _serialize_batch(db, existing)
    score_date, rows, data_as_of = _candidate_rows(db, research_date)
    # Stage one produces structure candidates; stage two is a hard historical
    # next-open qualification gate.  Observation-only rows are never padded
    # into the user-facing top five.
    for row in rows:
        row["next_open_scenario"] = _next_open_scenario(db, row["stock"], research_date)
        scenario = row["next_open_scenario"]
        historical_score = max(0.0, min(100.0, 50.0 + float(scenario.get("return_p50") or 0) * 10000 + float(scenario.get("up_ratio") or 0) * 25))
        row["historical_open_gap_score"] = historical_score
        row["liquidity_score"] = row["liquidity_percentile"] * 100
        row["sector_support_score"] = 0.0
        row["risk_penalty"] = 0.0
        row["final_candidate_score"] = round(
            row["close_structure_score"] * FINAL_SCORE_WEIGHTS["structure"]
            + historical_score * FINAL_SCORE_WEIGHTS["historical"]
            + row["liquidity_score"] * FINAL_SCORE_WEIGHTS["liquidity"], 2
        )
    qualified_rows = [row for row in rows if row["next_open_scenario"]["qualification_status"] == "qualified_candidate"]
    qualified_rows.sort(key=lambda row: row["final_candidate_score"], reverse=True)
    selected = _select_portfolio(qualified_rows, portfolio_mode)
    resolved_batch_type = batch_type or ("close_confirmed" if research_date >= date.today() else "historical_replay")
    complete_data = bool(data_as_of or score_date)
    status = "ready" if selected and complete_data else ("partial" if selected else "no_qualified_candidates")
    batch = CandidateBatch(research_date=research_date, generated_at=datetime.now(SHANGHAI_TZ).replace(tzinfo=None), data_as_of=data_as_of or score_date, batch_type=resolved_batch_type, strategy_version=STRATEGY_VERSION, portfolio_mode=portfolio_mode, status=status, reason=None if selected else "本批结构候选未通过次日开盘历史情景门槛，当前没有正式候选。", source_scope="A_SHARE", candidate_count=len(selected), environment_mode=environment_mode, data_nature=data_nature, data_source_name="local_daily_prices")
    db.add(batch); db.flush()
    for rank, row in enumerate(selected, 1):
        score = row["score"]
        mode = score.calculation_mode or "unknown"
        risk = []
        if mode != "full_fundamental": risk.append("基本面输入不完整，结果主要用于研究观察")
        if row["volatility"] is not None and row["volatility"] > 0.35: risk.append("近20日价格波动较高")
        close_return = row["close_3d_return"]
        scenario = row["next_open_scenario"]
        positive_reasons = [
            row["close_structure_summary"],
            f"20 日日均成交额通过截面流动性门槛（分位数 {row['liquidity_percentile'] * 100:.0f}%）。",
            (
                f"该股研究日前滚动窗口的隔夜跳空表现中位数为 "
                f"{scenario['return_p50'] * 100:.2f}%，正值样本占比为 "
                f"{scenario['up_ratio'] * 100:.0f}%。该统计不是条件匹配预测。"
            ),
        ]
        item = CandidateItem(batch_id=batch.id, symbol=row["stock"].symbol, stock_name=row["stock"].name, rank=rank, sector=row["sector_value"], role="主线候选" if rank == 1 else "策略候选", total_score=row["final_candidate_score"], qualification_status="qualified_candidate", factor_breakdown={"structure_score": row["close_structure_score"], "historical_open_gap_score": row["historical_open_gap_score"], "liquidity_score": row["liquidity_score"], "sector_support_score": row["sector_support_score"], "risk_penalty": row["risk_penalty"], "final_candidate_score": row["final_candidate_score"]}, positive_reasons=positive_reasons, risk_reasons=risk, avg_amount_20d=row["avg_amount"], liquidity_percentile_20d=row["liquidity_percentile"], calculation_mode=mode, data_status="available" if mode in {"full_fundamental", "partial_fundamental", "price_driven"} else "insufficient", data_as_of=data_as_of or score_date, detail_json={"trend_return_20d": row["trend"], "volatility_20d": row["volatility"], "recent_three_trading_dates": row["recent_three_trading_dates"], "recent_three_closes": row["recent_three_closes"], "close_3d_return": row["close_3d_return"], "close_structure_score": row["close_structure_score"], "close_structure_summary": row["close_structure_summary"], "price_audit": scenario["price_audit"], "sample_method": "same_stock_rolling_window", "condition_signature": f"symbol:{row['stock'].symbol}|raw_official_pre_close", "condition_bins": {"sector_condition": "not_applied"}, "external_catalyst": "当前未取得可追溯的外部催化证据，候选主要由市场与量价因子驱动。"})
        db.add(item); db.flush()
    db.commit()
    from app.services.return_protocol_v2 import upsert_v2_for_batch
    outcome_data_as_of = db.query(func.max(DailyPrice.trade_date)).scalar() or data_as_of or score_date or research_date
    upsert_v2_for_batch(db, batch, data_as_of=outcome_data_as_of)
    return _serialize_batch(db, batch)


def _with_display_metadata(
    payload: dict[str, Any],
    *,
    display_mode: str,
    expected_signal_date: date | None,
    target_open_date: date | None,
    fallback_reason: str | None = None,
) -> dict[str, Any]:
    payload.update({
        "display_mode": display_mode,
        "requested_date": expected_signal_date,
        "expected_signal_date": expected_signal_date,
        "actual_signal_date": payload.get("research_date"),
        "target_open_date": target_open_date,
        "fallback_reason": fallback_reason,
    })
    return payload


def resolve_display_candidate_batch(
    db: Session,
    *,
    now_shanghai: datetime | None = None,
    requested_replay_date: date | None = None,
    portfolio_mode: str = "concentrated",
) -> dict[str, Any]:
    """Resolve the persisted batch a user should see without generating one.

    The resolver first determines the last complete close from the A-share
    price store, then seeks an exact close-confirmed open-gap batch.  It may
    only fall back to an older persisted batch of the same strategy and mode.
    """
    if portfolio_mode not in {"concentrated", "diversified"}:
        raise ValueError("portfolio_mode must be concentrated or diversified")
    if requested_replay_date is not None:
        if requested_replay_date < OFFICIAL_REPLAY_START:
            raise ValueError("REPLAY_DATE_BEFORE_SUPPORTED_START")
        payload = get_candidate_batch(db, requested_replay_date, portfolio_mode)
        return _with_display_metadata(
            payload,
            display_mode="historical_replay" if payload["status"] not in {"not_generated", "unavailable"} else payload["status"],
            expected_signal_date=requested_replay_date,
            target_open_date=_next_target_open_date(requested_replay_date, now_shanghai or datetime.now(SHANGHAI_TZ), _a_share_trade_dates(db, date.max)),
        )

    now = now_shanghai or datetime.now(SHANGHAI_TZ)
    if now.tzinfo is None:
        now = now.replace(tzinfo=SHANGHAI_TZ)
    else:
        now = now.astimezone(SHANGHAI_TZ)
    dates = _a_share_trade_dates(db, now.date())
    complete_dates = [value for value in dates if value < now.date() or now.timetz().replace(tzinfo=None) >= CLOSE_DATA_READY_AT]
    expected = complete_dates[-1] if complete_dates else None
    if expected is None:
        payload = {"id": 0, "research_date": None, "generated_at": None, "data_as_of": None, "batch_type": "close_confirmed", "strategy_version": STRATEGY_VERSION, "portfolio_mode": portfolio_mode, "status": "not_generated", "reason": "本地A股日线中尚未确认任何完整收盘交易日。", "candidate_count": 0, "failure_reason": None, "source_scope": "A_SHARE", "items": []}
        return _with_display_metadata(payload, display_mode="not_generated", expected_signal_date=None, target_open_date=None)
    target_open_date = _next_target_open_date(expected, now, dates)
    visibility_filter = [] if _environment_mode() != "production" else [CandidateBatch.data_nature == "real_market"]
    exact = db.query(CandidateBatch).filter(
        CandidateBatch.research_date == expected,
        CandidateBatch.strategy_version == STRATEGY_VERSION,
        CandidateBatch.portfolio_mode == portfolio_mode,
        CandidateBatch.batch_type == "close_confirmed",
        CandidateBatch.status.in_(("ready", "partial", "no_qualified_candidates")), *visibility_filter,
    ).order_by(CandidateBatch.id.desc()).first()
    if exact:
        return _with_display_metadata(
            _serialize_batch(db, exact),
            display_mode="current" if exact.status != "no_qualified_candidates" else "no_qualified_candidates",
            expected_signal_date=expected,
            target_open_date=target_open_date,
        )
    fallback = db.query(CandidateBatch).filter(
        CandidateBatch.research_date <= expected,
        CandidateBatch.strategy_version == STRATEGY_VERSION,
        CandidateBatch.portfolio_mode == portfolio_mode,
        CandidateBatch.status.in_(("ready", "partial")), *visibility_filter,
    ).order_by(CandidateBatch.research_date.desc(), CandidateBatch.id.desc()).first()
    if fallback:
        fallback_target_open_date = _next_target_open_date(fallback.research_date, now, dates)
        return _with_display_metadata(
            _serialize_batch(db, fallback),
            display_mode="latest_available",
            expected_signal_date=expected,
            target_open_date=fallback_target_open_date,
            fallback_reason=f"预计信号日 {expected.isoformat()} 的批次尚未生成，当前展示最近可用批次 {fallback.research_date.isoformat()}。",
        )
    payload = {"id": 0, "research_date": expected, "generated_at": None, "data_as_of": None, "batch_type": "close_confirmed", "strategy_version": STRATEGY_VERSION, "portfolio_mode": portfolio_mode, "status": "not_generated", "reason": "预计信号日批次尚未生成，且不存在任何可回退的同策略有效批次。", "candidate_count": 0, "failure_reason": None, "source_scope": "A_SHARE", "items": []}
    return _with_display_metadata(payload, display_mode="not_generated", expected_signal_date=expected, target_open_date=target_open_date)


def get_candidate_batch(db: Session, research_date: date, portfolio_mode: str = "concentrated") -> dict[str, Any]:
    """Read an already persisted batch without creating data as a side effect.

    A read endpoint must distinguish "not generated" from "generated with no
    qualified candidates".  In particular, historical replay is only valid
    when it reads the persisted historical batch and never when it silently
    recomputes it from later database state.
    """
    if research_date < OFFICIAL_REPLAY_START:
        raise ValueError("REPLAY_DATE_BEFORE_SUPPORTED_START")
    if portfolio_mode not in {"concentrated", "diversified"}:
        raise ValueError("portfolio_mode must be concentrated or diversified")
    batch = db.query(CandidateBatch).filter(
        CandidateBatch.research_date == research_date,
        CandidateBatch.portfolio_mode == portfolio_mode,
        CandidateBatch.strategy_version == STRATEGY_VERSION,
    ).order_by(CandidateBatch.id.desc()).first()
    if batch:
        return _serialize_batch(db, batch)
    return {
        "id": 0,
        "research_date": research_date,
        "generated_at": None,
        "data_as_of": None,
        "batch_type": "historical_replay" if research_date < date.today() else "current",
        "strategy_version": STRATEGY_VERSION,
        "portfolio_mode": portfolio_mode,
        "status": "not_generated",
        "reason": "该日期和组合模式尚未生成候选批次；读取操作不会自动重新计算或补造候选。",
        "candidate_count": 0,
        "failure_reason": None,
        "source_scope": "A_SHARE",
        "items": [],
    }


def summarize_candidate_backtest(db: Session, start_date: date | None = None, end_date: date | None = None) -> dict[str, Any]:
    query = db.query(CandidateBatch).filter(CandidateBatch.status == "ready")
    if start_date: query = query.filter(CandidateBatch.research_date >= start_date)
    if end_date: query = query.filter(CandidateBatch.research_date <= end_date)
    batches = query.order_by(CandidateBatch.research_date).all()
    items = [item for batch in batches for item in db.query(CandidateItem).filter(CandidateItem.batch_id == batch.id).all()]
    outcomes = [outcome for item in items for outcome in db.query(RealizedOutcome).filter(
        RealizedOutcome.candidate_item_id == item.id,
        RealizedOutcome.result_status == "available",
        RealizedOutcome.return_protocol_version == "v2",
    ).all()]
    by_horizon = {}
    for horizon in ("T+3", "T+5", "T+10"):
        values = [o.actual_return for o in outcomes if o.horizon == horizon and o.actual_return is not None]
        by_horizon[horizon] = {"count": len(values), "average_return": mean(values) if values else None, "median_return": _percentile(values, 0.5) if values else None}
    values = [o.actual_return for o in outcomes if o.actual_return is not None]
    return {"data_status": "available" if values else "not_ready", "strategy_version": STRATEGY_VERSION, "start_date": batches[0].research_date if batches else start_date, "end_date": batches[-1].research_date if batches else end_date, "benchmark": "A股宽基代理（当前数据能力范围）", "batch_count": len(batches), "candidate_count": len(items), "total_return": mean(values) if values else None, "benchmark_return": None, "excess_return": None, "max_drawdown": None, "annualized_volatility": None, "sharpe_ratio": None, "win_rate": sum(value > 0 for value in values) / len(values) if values else None, "profit_loss_ratio": None, "horizons": by_horizon, "execution_methods": {"observation_close": "研究观察口径，不作为正式绩效", "T+1_open": "正式可交易回测主口径", "T+1_vwap": "VWAP口径暂不可用"}}


VALIDATION_HORIZONS = (
    ("NEXT_OPEN", "next_open"),
    ("T+3", "holding_3d"),
    ("T+5", "holding_5d"),
    ("T+10", "holding_10d"),
)
MINIMUM_STATISTICS_SAMPLE_SIZE = 30


def _validation_batches(
    db: Session,
    *,
    portfolio_mode: str,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[CandidateBatch]:
    if portfolio_mode not in {"concentrated", "diversified"}:
        raise ValueError("portfolio_mode must be concentrated or diversified")
    query = db.query(CandidateBatch).filter(
        CandidateBatch.strategy_version == STRATEGY_VERSION,
        CandidateBatch.portfolio_mode == portfolio_mode,
        CandidateBatch.source_scope == "A_SHARE",
        CandidateBatch.status.in_(("ready", "partial")),
        CandidateBatch.research_date >= OFFICIAL_REPLAY_START,
    )
    # The formal strategy-validation endpoints are never allowed to surface
    # acceptance fixtures.  Preview data has its own frontend-only route and
    # must not become visible merely because the server runs in a non-prod
    # environment.
    query = query.filter(CandidateBatch.data_nature == "real_market")
    if start_date:
        query = query.filter(CandidateBatch.research_date >= start_date)
    if end_date:
        query = query.filter(CandidateBatch.research_date <= end_date)
    return query.order_by(CandidateBatch.research_date.asc(), CandidateBatch.id.asc()).all()


def _validation_items(db: Session, batches: list[CandidateBatch]) -> list[CandidateItem]:
    """Return only formal, persisted candidate selections for validation.

    Research-list additions, observation-only rows and rejected rows must never
    alter the formal candidate strategy's historical result distribution.
    """
    batch_ids = [batch.id for batch in batches]
    if not batch_ids:
        return []
    return db.query(CandidateItem).filter(
        CandidateItem.batch_id.in_(batch_ids),
        CandidateItem.source == "system_candidate",
        CandidateItem.qualification_status == "qualified_candidate",
    ).order_by(CandidateItem.batch_id.asc(), CandidateItem.rank.asc()).all()


def _period_validation_statistics(outcomes: list[RealizedOutcome], horizon: str) -> dict[str, Any]:
    values = [float(outcome.actual_return) for outcome in outcomes if outcome.horizon == horizon and outcome.result_status == "available" and outcome.actual_return is not None]
    sample_size = len(values)
    if sample_size < MINIMUM_STATISTICS_SAMPLE_SIZE:
        return {
            "status": "sample_insufficient",
            "sample_size": sample_size,
            "return_p20": None,
            "return_p50": None,
            "return_p80": None,
            "positive_ratio": None,
        }
    return {
        "status": "available",
        "sample_size": sample_size,
        "return_p20": _percentile(values, 0.2),
        "return_p50": _percentile(values, 0.5),
        "return_p80": _percentile(values, 0.8),
        "positive_ratio": sum(value > 0 for value in values) / sample_size,
    }


def summarize_strategy_validation(
    db: Session,
    *,
    portfolio_mode: str = "concentrated",
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict[str, Any]:
    """Aggregate only persisted A-share candidate batches and actual outcomes.

    This intentionally does not derive a continuous portfolio curve. Period
    results are cross-sectional distributions of completed candidate outcomes,
    not a synthetic trading strategy NAV.
    """
    batches = _validation_batches(db, portfolio_mode=portfolio_mode, start_date=start_date, end_date=end_date)
    items = _validation_items(db, batches)
    outcomes = [outcome for item in items for outcome in db.query(RealizedOutcome).filter(
        RealizedOutcome.candidate_item_id == item.id,
        RealizedOutcome.return_protocol_version == "v2",
    ).all()]
    period_statistics = {key: _period_validation_statistics(outcomes, horizon) for horizon, key in VALIDATION_HORIZONS}
    item_ids_by_batch = {batch.id: [] for batch in batches}
    for item in items:
        item_ids_by_batch[item.batch_id].append(item.id)
    completed_batches = [batch for batch in batches if any(
        outcome.result_status == "available"
        for item_id in item_ids_by_batch[batch.id]
        for outcome in db.query(RealizedOutcome).filter(
            RealizedOutcome.candidate_item_id == item_id,
            RealizedOutcome.return_protocol_version == "v2",
        ).all()
    )]
    maturity = {
        key: {
            "available_outcome_count": statistic["sample_size"],
            "remaining_to_distribution": max(0, MINIMUM_STATISTICS_SAMPLE_SIZE - statistic["sample_size"]),
            "distribution_ready": statistic["status"] == "available",
        }
        for key, statistic in period_statistics.items()
    }
    return {
        "status": "ready" if batches and any(value["status"] == "available" for value in period_statistics.values()) else ("partial" if batches else "not_ready"),
        "data_mode": "real" if batches else "empty",
        "validation_stage": "cross_batch_statistics" if batches and all(value["status"] == "available" for value in period_statistics.values()) else "batch_replay_only",
        "metadata": {
            "strategy_version": STRATEGY_VERSION,
            "validation_start": batches[0].research_date if batches else OFFICIAL_REPLAY_START,
            "validation_end": batches[-1].research_date if batches else None,
            "portfolio_mode": portfolio_mode,
            "data_as_of": max((batch.data_as_of for batch in batches if batch.data_as_of), default=None),
            "data_nature": "real_market" if batches else "unavailable",
            "formal_data_only": True,
            "price_basis": "next_open_from_signal_close",
            "minimum_distribution_sample": MINIMUM_STATISTICS_SAMPLE_SIZE,
        },
        "batch_summary": {"batch_count": len(batches), "candidate_count": len(items), "completed_batch_count": len(completed_batches), "completed_outcome_count": sum(outcome.result_status == "available" for outcome in outcomes), "latest_batch_date": batches[-1].research_date if batches else None},
        "outcome_completion": {key: period_statistics[key]["sample_size"] for _, key in VALIDATION_HORIZONS},
        "statistics_readiness": {key: {"sample_size": statistic["sample_size"], "minimum_required": MINIMUM_STATISTICS_SAMPLE_SIZE, "is_ready": statistic["status"] == "available"} for key, statistic in period_statistics.items()},
        "period_statistics": period_statistics,
        "maturity": maturity,
        "unavailable_metrics": ["continuous_portfolio_nav", "cumulative_return", "annualized_return", "benchmark_return", "excess_return", "max_drawdown", "sharpe_ratio", "profit_loss_ratio"],
    }


def list_strategy_validation_replays(db: Session, *, portfolio_mode: str = "concentrated") -> dict[str, Any]:
    batches = _validation_batches(db, portfolio_mode=portfolio_mode)
    entries = []
    for batch in batches:
        item_ids = [item.id for item in _validation_items(db, [batch])]
        completed = db.query(RealizedOutcome).filter(
            RealizedOutcome.candidate_item_id.in_(item_ids),
            RealizedOutcome.result_status == "available",
            RealizedOutcome.return_protocol_version == "v2",
        ).count() if item_ids else 0
        if completed:
            entries.append({"batch_id": batch.id, "research_date": batch.research_date, "portfolio_mode": batch.portfolio_mode, "status": batch.status, "candidate_count": batch.candidate_count or len(item_ids), "completed_outcome_count": completed, "data_as_of": batch.data_as_of, "data_nature": batch.data_nature})
    return {"items": entries}


def _result_position(actual_return: float | None, scenario: dict[str, Any] | None) -> str:
    if actual_return is None or not scenario or scenario.get("sample_size", 0) < 30:
        return "unavailable"
    p20, p50, p80 = scenario.get("return_p20"), scenario.get("return_p50"), scenario.get("return_p80")
    if None in (p20, p50, p80):
        return "unavailable"
    if actual_return > p80: return "above_p80"
    if actual_return >= p50: return "p50_to_p80"
    if actual_return >= p20: return "p20_to_p50"
    return "below_p20"


def get_strategy_validation_replay(db: Session, *, batch_id: int) -> dict[str, Any]:
    batch = db.query(CandidateBatch).filter(CandidateBatch.id == batch_id).first()
    if not batch or batch.research_date < OFFICIAL_REPLAY_START or batch.strategy_version != STRATEGY_VERSION or batch.source_scope != "A_SHARE" or batch.status not in {"ready", "partial"}:
        raise ValueError("VALIDATION_REPLAY_BATCH_NOT_AVAILABLE")
    if batch.data_nature != "real_market":
        raise ValueError("VALIDATION_REPLAY_BATCH_NOT_AVAILABLE")
    payload = _serialize_batch(db, batch)
    rows = []
    for item in payload["items"]:
        if item.get("source") != "system_candidate" or item.get("qualification_status") != "qualified_candidate":
            continue
        scenarios = {scenario["horizon"]: scenario for scenario in item["scenarios"]}
        outcomes = {outcome["horizon"]: outcome for outcome in item["realized_outcomes"]}
        formatted = {}
        for horizon, key in VALIDATION_HORIZONS:
            outcome = outcomes.get(horizon, {})
            formatted[key] = {"status": outcome.get("result_status", "pending"), "actual_return": outcome.get("actual_return"), "result_position": _result_position(outcome.get("actual_return"), scenarios.get(horizon))}
        rows.append({
            "candidate_item_id": item["id"], "symbol": item["symbol"], "stock_name": item["name"], "sector": item["sector"],
            "signal_date": batch.research_date, "target_open_date": outcomes.get("NEXT_OPEN", {}).get("entry_date"),
            "portfolio_mode": batch.portfolio_mode, "reasons": (item["positive_reasons"] or [])[:2],
            "recent_three_closes": item["detail"].get("recent_three_closes"), "scenarios": scenarios, "outcomes": formatted,
            "data_status": item["data_status"], "price_basis": "信号日收盘至下一交易日开盘",
        })
    return {"batch": {"batch_id": batch.id, "research_date": batch.research_date, "portfolio_mode": batch.portfolio_mode, "strategy_version": batch.strategy_version, "data_as_of": batch.data_as_of, "status": batch.status, "data_nature": batch.data_nature}, "items": rows}
