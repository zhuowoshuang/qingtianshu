from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Callable

import numpy as np
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.daily_price import DailyPrice
from app.models.financial_metric import FinancialMetric
from app.models.stock import Stock
from app.models.technical_indicator import TechnicalIndicator
from app.services.scoring import (
    _latest_financial_for_stock,
    _previous_financial_for_stock,
    calculate_growth_score,
    calculate_quality_score,
    calculate_risk_score,
    calculate_trend_score,
    calculate_valuation_score,
)

COMMISSION_RATE = 0.00025
STAMP_DUTY_RATE = 0.0005
MIN_COMMISSION = 5.0
TRANSFER_FEE_RATE = 0.00001
SLIPPAGE_RATE = 0.001
BACKTEST_METHOD_VERSION = "backtest_v2_t1"


class BacktestCancelledError(RuntimeError):
    """Raised at deterministic checkpoints when a persisted task is cancelled."""


def _check_cancelled(should_cancel: Callable[[], bool] | None) -> None:
    if should_cancel and should_cancel():
        raise BacktestCancelledError("回测任务已取消")

_STRATEGY_DIR = Path(__file__).resolve().parents[1] / "strategies"
_STRATEGY_MAP = {
    "qingshu_1_short": "qingshu_1_short.json",
    "qingshu_2_mid": "qingshu_2_mid.json",
    "qingshu_3_mid_long": "qingshu_3_mid_long.json",
    "qingshu_4_long": "qingshu_4_long.json",
}


def load_strategy_config(strategy_id: str) -> dict:
    strategy_file = _STRATEGY_MAP.get(strategy_id)
    if not strategy_file:
        raise ValueError("未找到对应策略配置")
    with open(_STRATEGY_DIR / strategy_file, "r", encoding="utf-8") as handle:
        return json.load(handle)


def build_backtest_cache_key(user_id: int, stock_code: str, strategy_id: str, start_date: str, end_date: str, rebalance_frequency: str) -> str:
    return f"backtest:{user_id}:{stock_code}:{strategy_id}:{start_date}:{end_date}:{rebalance_frequency}"


def get_backtest_metadata(db: Session, market: str, stock_code: str | None = None) -> dict:
    stock_query = db.query(Stock.id).filter(Stock.market == market)
    if stock_code:
        stock_query = stock_query.filter(Stock.symbol == stock_code)
    stock_ids = [row[0] for row in stock_query.all()]
    if not stock_ids:
        return {
            "market": market,
            "earliest_date": None,
            "latest_date": None,
            "trade_day_count": 0,
            "sample_count": 0,
            "price_count": 0,
            "fees": {
                "commission_rate": COMMISSION_RATE,
                "stamp_duty_rate": STAMP_DUTY_RATE,
                "transfer_fee_rate": TRANSFER_FEE_RATE,
                "min_commission": MIN_COMMISSION,
                "slippage_rate": SLIPPAGE_RATE,
            },
            "assumptions": {
                "has_slippage": True,
                "has_commission": True,
                "handles_limit_lock": False,
                "handles_suspension": False,
                "benchmark": "selected_stock_buy_and_hold",
            },
        }

    earliest = db.query(func.min(DailyPrice.trade_date)).filter(DailyPrice.stock_id.in_(stock_ids)).scalar()
    latest = db.query(func.max(DailyPrice.trade_date)).filter(DailyPrice.stock_id.in_(stock_ids)).scalar()
    trade_day_count = db.query(func.count(func.distinct(DailyPrice.trade_date))).filter(DailyPrice.stock_id.in_(stock_ids)).scalar() or 0
    price_count = db.query(DailyPrice).filter(DailyPrice.stock_id.in_(stock_ids)).count()
    return {
        "market": market,
        "earliest_date": str(earliest) if earliest else None,
        "latest_date": str(latest) if latest else None,
        "trade_day_count": trade_day_count,
        "sample_count": len(stock_ids),
        "price_count": price_count,
        "fees": {
            "commission_rate": COMMISSION_RATE,
            "stamp_duty_rate": STAMP_DUTY_RATE,
            "transfer_fee_rate": TRANSFER_FEE_RATE,
            "min_commission": MIN_COMMISSION,
            "slippage_rate": SLIPPAGE_RATE,
        },
        "assumptions": {
            "has_slippage": True,
            "has_commission": True,
            "handles_limit_lock": False,
            "handles_suspension": False,
            "benchmark": "selected_stock_buy_and_hold" if stock_code else "market_proxy",
        },
    }


def _get_stock_context(db: Session, stock_code: str, market: str):
    stock = db.query(Stock).filter(Stock.symbol == stock_code, Stock.market == market).first()
    if not stock:
        raise ValueError("未找到该股票")
    return stock


def _normalize_strategy_config(raw: dict, strategy_id: str) -> dict:
    defaults = raw.get("default_params", {})
    # 从 JSON 文件加载权重和阈值（不再硬编码）
    weights = raw.get("weights", {"quality": 0.2, "valuation": 0.2, "growth": 0.2, "trend": 0.2, "risk": 0.2})
    thresholds = raw.get("thresholds", {"enter": 55, "reduce": 45})
    return {
        "strategy_id": strategy_id,
        "name": raw.get("name", strategy_id),
        "horizon": raw.get("horizon", ""),
        "description": raw.get("description", ""),
        "lookback_days": int(defaults.get("lookback_days", 60)),
        "rebalance": defaults.get("rebalance", "monthly"),
        "weights": weights,
        "thresholds": thresholds,
    }


def _score_selected_stock(db: Session, stock_id: int, ref_date: date, strategy_cfg: dict) -> dict | None:
    price = db.query(DailyPrice).filter(DailyPrice.stock_id == stock_id, DailyPrice.trade_date <= ref_date).order_by(DailyPrice.trade_date.desc()).first()
    financial = _latest_financial_for_stock(db, stock_id, ref_date)
    prev_financial = _previous_financial_for_stock(db, stock_id, financial)
    tech = db.query(TechnicalIndicator).filter(TechnicalIndicator.stock_id == stock_id, TechnicalIndicator.trade_date <= ref_date).order_by(TechnicalIndicator.trade_date.desc()).first()
    if not price or (financial is None and tech is None):
        return None

    quality, _ = calculate_quality_score(financial, prev_financial)
    valuation, _ = calculate_valuation_score(price, financial)
    growth, _ = calculate_growth_score(financial)
    trend, trend_details = calculate_trend_score(price, tech)
    risk, _ = calculate_risk_score(financial, price, tech)

    weighted = (
        quality * strategy_cfg["weights"]["quality"]
        + valuation * strategy_cfg["weights"]["valuation"]
        + growth * strategy_cfg["weights"]["growth"]
        + trend * strategy_cfg["weights"]["trend"]
        + risk * strategy_cfg["weights"]["risk"]
    )
    return {
        "quality": quality,
        "valuation": valuation,
        "growth": growth,
        "trend": trend,
        "risk": risk,
        "weighted_score": round(weighted * 4, 2),
        "trend_details": trend_details,
    }


def _assess_backtest_support(db: Session, stock_id: int, start: date, end: date, price_count: int) -> dict:
    # 放宽要求：只要有价格数据就可以走因子回测，缺少财务或技术指标时降级为趋势评分
    has_financial = _latest_financial_for_stock(db, stock_id, end) is not None
    has_technical = db.query(TechnicalIndicator.id).filter(
        TechnicalIndicator.stock_id == stock_id,
        TechnicalIndicator.trade_date <= end,
    ).first() is not None
    basic_available = price_count >= 5
    # 放宽：只要有价格数据 + 至少一种补充数据（财务或技术）就允许因子回测
    factor_available = basic_available and (has_financial or has_technical)
    return {
        "basic_available": basic_available,
        "factor_available": factor_available,
        "financial_available": has_financial,
        "technical_available": has_technical,
        "price_count": price_count,
        "recommended_mode": "factor" if factor_available else "basic" if basic_available else "unavailable",
        "factor_reason": None
        if factor_available
        else "缺少可用财务或技术数据，请选择样本股（如 002415 海康威视 / 600519 贵州茅台）。",
        "basic_reason": None if basic_available else "选定日期范围内行情样本不足，建议扩大日期范围。",
    }


# ──────────────────────────────────────────────────────────────────
# 回测准备状态契约（READY / PARTIAL / NOT_READY）
# 严格复用 _assess_backtest_support 的判断语义，不引入新的可用性口径，
# 不改变策略阈值，仅产出面向用户的结构化 readiness 描述。
# ──────────────────────────────────────────────────────────────────
READY_MIN_PRICE_COUNT = 5  # 与 _assess_backtest_support 的 basic_available 阈值一致
READY_MIN_TRADING_DAYS = 10  # 与 run_backtest 中 len(prices) < 10 的硬门槛一致


def assess_backtest_readiness(
    db: Session,
    stock_code: str,
    market: str,
    strategy_id: str,
    start_date: str,
    end_date: str,
) -> dict:
    """评估指定样本+策略+日期区间的回测准备状态。

    返回结构严格遵守前端 readiness 契约：
      status: READY | PARTIAL | NOT_READY
      reasonCodes / missingFields / availableRange / requestedRange
      availableTradingDays / requiredTradingDays
    任何字段缺失都显式给出空值，绝不伪造可用性。
    """
    stock = db.query(Stock).filter(Stock.symbol == stock_code, Stock.market == market).first()
    if not stock:
        return {
            "status": "NOT_READY",
            "symbol": stock_code,
            "name": "",
            "market": market,
            "strategyId": strategy_id,
            "requestedRange": {"startDate": start_date, "endDate": end_date},
            "availableRange": {"startDate": None, "endDate": None},
            "availableTradingDays": 0,
            "requiredTradingDays": READY_MIN_TRADING_DAYS,
            "priceBarsAvailable": False,
            "factorDataAvailable": False,
            "missingFields": ["stock"],
            "reasonCodes": ["sample_not_selected", "market_not_supported"],
            "message": "未找到该股票样本，请重新选择。",
        }

    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
    except (ValueError, TypeError):
        return {
            "status": "NOT_READY",
            "symbol": stock_code,
            "name": stock.name or stock_code,
            "market": market,
            "strategyId": strategy_id,
            "requestedRange": {"startDate": start_date, "endDate": end_date},
            "availableRange": {"startDate": None, "endDate": None},
            "availableTradingDays": 0,
            "requiredTradingDays": READY_MIN_TRADING_DAYS,
            "priceBarsAvailable": False,
            "factorDataAvailable": False,
            "missingFields": ["date_range"],
            "reasonCodes": ["requested_range_out_of_coverage"],
            "message": "请求日期格式无效，请重新设置开始与结束日期。",
        }

    prices = (
        db.query(DailyPrice)
        .filter(DailyPrice.stock_id == stock.id, DailyPrice.trade_date >= start, DailyPrice.trade_date <= end)
        .order_by(DailyPrice.trade_date.asc())
        .all()
    )
    price_count = len(prices)

    # 真实可用区间（仅限请求区间内实际有行情的日子）
    if prices:
        available_start = prices[0].trade_date
        available_end = prices[-1].trade_date
        available_trading_days = price_count
    else:
        available_start = None
        available_end = None
        available_trading_days = 0

    support = _assess_backtest_support(db, stock.id, start, end, price_count)
    basic_available = bool(support["basic_available"])
    factor_available = bool(support["factor_available"])

    missing_fields: list[str] = []
    reason_codes: list[str] = []

    if price_count <= 0:
        missing_fields.append("price_history")
        reason_codes.append("price_history_missing")
    if available_trading_days < READY_MIN_TRADING_DAYS:
        reason_codes.append("insufficient_trading_days")
    if not support.get("financial_available"):
        missing_fields.append("financial_snapshot")
        reason_codes.append("factor_data_missing")
    if not support.get("technical_available"):
        missing_fields.append("technical_indicator")
        reason_codes.append("factor_data_missing")

    # 状态聚合：保持与 run_backtest 的真实可运行性一致
    # - 基础回测真实可运行条件：price_count >= 5 且 >= 10 条才不会被 run_backtest 拒绝
    # - 完整因子可运行：basic_available 且 (financial 或 technical)
    basic_runnable = basic_available and available_trading_days >= READY_MIN_TRADING_DAYS

    if basic_runnable and factor_available:
        status = "READY"
        message = "数据准备完成，可运行完整因子回测。"
        reason_codes = [code for code in reason_codes if code != "factor_data_missing"]
        missing_fields = []
    elif basic_runnable:
        status = "PARTIAL"
        message = "基础行情回测可运行，部分扩展因子暂不可用，本次仅使用基础行情字段。"
        reason_codes = [code for code in reason_codes if code not in ("insufficient_trading_days", "price_history_missing")]
    else:
        status = "NOT_READY"
        if price_count <= 0:
            message = "选定日期范围内暂无可用行情数据，请调整区间或更换样本。"
        elif available_trading_days < READY_MIN_TRADING_DAYS:
            message = (
                f"当前选择区间需要至少 {READY_MIN_TRADING_DAYS} 个交易日，"
                f"该样本仅有 {available_trading_days} 个有效交易日，请扩大回测区间或更换样本。"
            )
        else:
            message = "当前样本暂不满足回测条件，请参考缺失字段与建议下一步处理。"

    return {
        "status": status,
        "symbol": stock_code,
        "name": stock.name or stock_code,
        "market": market,
        "strategyId": strategy_id,
        "requestedRange": {"startDate": start_date, "endDate": end_date},
        "availableRange": {
            "startDate": available_start.isoformat() if available_start else None,
            "endDate": available_end.isoformat() if available_end else None,
        },
        "availableTradingDays": available_trading_days,
        "requiredTradingDays": READY_MIN_TRADING_DAYS,
        "priceBarsAvailable": price_count > 0,
        "factorDataAvailable": factor_available,
        "missingFields": missing_fields,
        "reasonCodes": reason_codes,
        "message": message,
    }


def _build_basic_backtest_result(
    stock: Stock,
    prices: list[DailyPrice],
    initial_capital: float,
    support: dict,
    strategy_cfg: dict,
    rebalance: str,
    should_cancel: Callable[[], bool] | None = None,
) -> dict:
    first_close = prices[0].close
    last_close = prices[-1].close
    shares = initial_capital / first_close if first_close else 0
    equity_curve = []
    monthly_returns = []
    prev_equity = initial_capital

    for index, price in enumerate(prices):
        if index % 25 == 0:
            _check_cancelled(should_cancel)
        equity = round(shares * price.close, 2) if shares else initial_capital
        # 基础模式无市场等权基准，benchmark 与 equity 同值；前端会据 mode=basic 降级展示
        equity_curve.append({"date": price.trade_date.isoformat(), "equity": equity, "benchmark": equity})
        if index > 0:
            month = price.trade_date.strftime("%Y-%m")
            daily_return = (equity - prev_equity) / prev_equity if prev_equity else 0
            if not monthly_returns or monthly_returns[-1]["month"] != month:
                monthly_returns.append({"month": month, "strategy_return": round(daily_return * 100, 2), "benchmark_return": None, "excess_return": None})
            else:
                current_strategy = monthly_returns[-1]["strategy_return"] / 100
                monthly_returns[-1]["strategy_return"] = round((1 + current_strategy) * (1 + daily_return) * 100 - 100, 2)
                monthly_returns[-1]["benchmark_return"] = None
                monthly_returns[-1]["excess_return"] = None
        prev_equity = equity

    total_return = (equity_curve[-1]["equity"] - initial_capital) / initial_capital if initial_capital else 0
    period_days = max((prices[-1].trade_date - prices[0].trade_date).days, 1)
    annual_return = (1 + total_return) ** (365 / period_days) - 1 if total_return > -1 else -1
    return {
        "user_visible_message": "研究测算 / 非实盘 / 不代表未来收益",
        "stock_code": stock.symbol,
        "stock_name": stock.name,
        "market": stock.market,
        "strategy_id": strategy_cfg["strategy_id"],
        "strategy_name": f"{strategy_cfg['name']}（基础行情回测）",
        "rebalance_frequency": rebalance,
        "total_return": round(total_return * 100, 2),
        "annual_return": round(annual_return * 100, 2),
        # 基础模式仅买入持有，无市场基准/无调仓，下列指标无意义：用 null 显式标记不可用，避免占位 0 被前端当真实展示
        "benchmark_return": None,
        "excess_return": None,
        "sharpe_ratio": None,
        "win_rate": None,
        "max_drawdown": round(_max_drawdown([point["equity"] for point in equity_curve]) * 100, 2),
        "total_trades": 1,
        "equity_curve": equity_curve,
        "monthly_returns": monthly_returns,
        "trade_log": [
            {
                "date": prices[0].trade_date.isoformat(),
                "action": "BUY_AND_HOLD",
                "symbol": stock.symbol,
                "name": stock.name,
                "price": round(first_close, 2),
                "shares": round(shares, 2),
                "strategy_id": strategy_cfg["strategy_id"],
                "strategy_name": f"{strategy_cfg['name']}（基础行情回测）",
            }
        ],
        "support": support,
        "mode": "basic",
    }


def _max_drawdown(values: list[float]) -> float:
    peak = values[0]
    worst = 0.0
    for value in values:
        peak = max(peak, value)
        if peak > 0:
            worst = max(worst, (peak - value) / peak)
    return worst


def _build_market_benchmark(db: Session, market: str, exclude_stock_id: int, start: date, end: date, initial_capital: float) -> list[dict]:
    """构建市场等权基准曲线（排除目标股票，避免自我对比）"""
    # 获取同市场所有股票的 ID（排除目标股票）
    all_stock_ids = [
        row[0] for row in db.query(Stock.id).filter(Stock.market == market, Stock.id != exclude_stock_id).limit(200).all()
    ]
    if not all_stock_ids:
        return [{"date": start.isoformat(), "value": initial_capital}]

    # 获取这些股票在回测期间的价格
    prices = (
        db.query(DailyPrice.trade_date, DailyPrice.stock_id, DailyPrice.close)
        .filter(
            DailyPrice.stock_id.in_(all_stock_ids),
            DailyPrice.trade_date >= start,
            DailyPrice.trade_date <= end,
        )
        .order_by(DailyPrice.trade_date.asc())
        .all()
    )

    if not prices:
        return [{"date": start.isoformat(), "value": initial_capital}]

    # 按日期分组，计算每日等权平均价
    from collections import defaultdict
    date_closes = defaultdict(list)
    for td, sid, close in prices:
        date_closes[td].append(close if close else 0)

    # 构建基准曲线（以第一天为基准 1.0）
    sorted_dates = sorted(date_closes.keys())
    if not sorted_dates:
        return [{"date": start.isoformat(), "value": initial_capital}]

    base_avg = sum(date_closes[sorted_dates[0]]) / len(date_closes[sorted_dates[0]]) if date_closes[sorted_dates[0]] else 1

    curve = []
    for td in sorted_dates:
        if date_closes[td]:
            avg = sum(date_closes[td]) / len(date_closes[td])
            ratio = avg / base_avg if base_avg > 0 else 1.0
            curve.append({"date": td.isoformat(), "value": round(initial_capital * ratio, 2)})

    return curve if curve else [{"date": start.isoformat(), "value": initial_capital}]


def _compute_risk_metrics(equity_values: list[float], benchmark_curve: list[dict], daily_returns: list[float], total_return: float, benchmark_return: float, max_drawdown: float, annual_return: float) -> tuple[dict, dict]:
    """计算完整风险指标体系，返回 (metrics, risk_stats)"""
    risk = {}

    # Beta & Alpha（策略日收益 vs 基准日收益的回归）
    if len(benchmark_curve) >= 10 and len(daily_returns) >= 5:
        bench_values = [item["value"] for item in benchmark_curve]
        bench_returns = [(bench_values[i] - bench_values[i - 1]) / bench_values[i - 1]
                        for i in range(1, len(bench_values)) if bench_values[i - 1] > 0]
        n = min(len(daily_returns), len(bench_returns))
        if n >= 5:
            try:
                cov = np.cov(daily_returns[:n], bench_returns[:n])[0][1]
                bench_var = np.var(bench_returns[:n])
                beta = cov / bench_var if bench_var > 0 else 1.0
                risk["beta"] = round(beta, 2)
                risk["alpha"] = round(annual_return - beta * benchmark_return, 4)
            except Exception:
                pass

    # Sortino ratio（只惩罚下行波动）
    if daily_returns:
        downside = [r for r in daily_returns if r < 0]
        if downside:
            downside_std = np.std(downside) if len(downside) > 1 else np.std(daily_returns)
            risk["sortino_ratio"] = round(np.mean(daily_returns) / downside_std * np.sqrt(252), 2) if downside_std > 0 else 0

    # Calmar ratio（年化收益 / 最大回撤）
    if max_drawdown > 0.001:
        risk["calmar_ratio"] = round(annual_return / max_drawdown, 2)

    # 盈亏比
    risk.setdefault("beta", 0)
    risk.setdefault("alpha", 0)
    risk.setdefault("sortino_ratio", 0)
    risk.setdefault("calmar_ratio", 0)

    metrics = {
        "total_return": round(total_return * 100, 2),
        "annual_return": round(annual_return * 100, 2),
        "benchmark_return": round(benchmark_return * 100, 2),
        "max_drawdown": round(max_drawdown * 100, 2),
        "beta": float(risk["beta"]) if isinstance(risk["beta"], (float, np.floating)) else risk["beta"],
        "alpha": float(risk["alpha"]) if isinstance(risk["alpha"], (float, np.floating)) else risk["alpha"],
        "sortino_ratio": float(risk["sortino_ratio"]) if isinstance(risk["sortino_ratio"], (float, np.floating)) else risk["sortino_ratio"],
        "calmar_ratio": float(risk["calmar_ratio"]) if isinstance(risk["calmar_ratio"], (float, np.floating)) else risk["calmar_ratio"],
    }

    return metrics, risk


def run_backtest(
    db: Session,
    strategy: str,
    market: str,
    start_date: str,
    end_date: str,
    rebalance: str = "monthly",
    initial_capital: float = 1000000.0,
    stock_code: str | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> dict:
    _check_cancelled(should_cancel)
    if not stock_code:
        return {"error": "请先选择具体股票后再运行回测"}
    if market == "HK":
        return {"error": "港股缺少逐证券每手股数和交易费用版本，当前拒绝生成可能失真的正式回测。"}

    stock = _get_stock_context(db, stock_code, market)
    raw_strategy = load_strategy_config(strategy)
    strategy_cfg = _normalize_strategy_config(raw_strategy, strategy)

    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    prices = (
        db.query(DailyPrice)
        .filter(DailyPrice.stock_id == stock.id, DailyPrice.trade_date >= start, DailyPrice.trade_date <= end)
        .order_by(DailyPrice.trade_date.asc())
        .all()
    )
    if not prices:
        return {"error": "该股票在所选日期范围内暂无可用行情数据。"}
    support = _assess_backtest_support(db, stock.id, start, end, len(prices))
    if not support["factor_available"] and support["basic_available"]:
        return _build_basic_backtest_result(stock, prices, initial_capital, support, strategy_cfg, rebalance, should_cancel)
    if len(prices) < 10:
        return {"error": "该股票在选定日期范围内缺少财务或评分数据。建议扩大日期范围或选择完整链路样本（如 002415 海康威视 / 600519 贵州茅台 / 000776 广发证券）。"}

    # 构建市场基准（同市场所有股票等权组合）
    benchmark_curve = _build_market_benchmark(db, market, stock.id, prices[0].trade_date, prices[-1].trade_date, initial_capital)

    trade_dates = [item.trade_date for item in prices]
    price_map = {item.trade_date: item for item in prices}
    benchmark_map = {item["date"]: item["value"] for item in benchmark_curve}
    rebalance_days = 21 if rebalance == "monthly" else 63

    cash = initial_capital
    shares = 0
    entry_cost = 0.0
    trade_log = []
    equity_curve = []
    monthly_returns = []
    last_rebalance_index = -rebalance_days
    benchmark_start_close = prices[0].close
    prev_equity = initial_capital
    prev_benchmark = initial_capital
    strategy_snapshots = []
    pending_order = None

    for index, trade_date in enumerate(trade_dates):
        if index % 10 == 0:
            _check_cancelled(should_cancel)
        price = price_map[trade_date]
        current_equity = cash + shares * price.close
        benchmark_equity = benchmark_map.get(trade_date.isoformat(), prev_benchmark)

        # Signals are formed after the signal day's close and can only execute
        # on the next available trading bar.  This removes same-close lookahead.
        if pending_order is not None:
            signal = pending_order["signal"]
            weighted_score = pending_order["weighted_score"]
            raw_execution_price = price.open if price.open and price.open > 0 else price.close
            execution_price = raw_execution_price * (1 + SLIPPAGE_RATE) if signal == "buy" else raw_execution_price * (1 - SLIPPAGE_RATE)
            if signal == "buy" and shares == 0:
                buyable = int(cash / max(execution_price, 0.01) / 100) * 100
                if buyable > 0:
                    buy_amount = buyable * execution_price
                    commission = max(buy_amount * COMMISSION_RATE, MIN_COMMISSION)
                    transfer_fee = buy_amount * TRANSFER_FEE_RATE
                    total_needed = buy_amount + commission + transfer_fee
                    if cash >= total_needed:
                        cash -= total_needed
                        shares = buyable
                        entry_cost = total_needed / buyable
                        trade_log.append({
                            "date": trade_date.isoformat(),
                            "signal_date": pending_order["signal_date"],
                            "action": "BUY",
                            "symbol": stock.symbol,
                            "name": stock.name,
                            "price": round(execution_price, 2),
                            "shares": buyable,
                            "strategy_id": strategy_cfg["strategy_id"],
                            "strategy_name": strategy_cfg["name"],
                            "weighted_score": weighted_score,
                        })
            elif signal == "sell" and shares > 0:
                sold_shares = shares
                sell_amount = sold_shares * execution_price
                commission = max(sell_amount * COMMISSION_RATE, MIN_COMMISSION)
                stamp_duty = sell_amount * STAMP_DUTY_RATE
                transfer_fee = sell_amount * TRANSFER_FEE_RATE
                net_proceeds = sell_amount - commission - stamp_duty - transfer_fee
                cash += net_proceeds
                pnl = net_proceeds - entry_cost * sold_shares
                trade_log.append({
                    "date": trade_date.isoformat(),
                    "signal_date": pending_order["signal_date"],
                    "action": "SELL",
                    "symbol": stock.symbol,
                    "name": stock.name,
                    "price": round(execution_price, 2),
                    "shares": sold_shares,
                    "strategy_id": strategy_cfg["strategy_id"],
                    "strategy_name": strategy_cfg["name"],
                    "weighted_score": weighted_score,
                    "pnl": round(pnl, 2),
                })
                shares = 0
                entry_cost = 0.0
            pending_order = None

        current_equity = cash + shares * price.close

        should_rebalance = index == 0 or index - last_rebalance_index >= rebalance_days
        if should_rebalance:
            last_rebalance_index = index
            score_bundle = _score_selected_stock(db, stock.id, trade_date, strategy_cfg)
            if score_bundle is None and support["basic_available"]:
                return _build_basic_backtest_result(stock, prices, initial_capital, support, strategy_cfg, rebalance, should_cancel)
            if score_bundle is None:
                return {"error": "该股票在选定日期范围内缺少财务或评分数据。建议扩大日期范围或选择完整链路样本（如 002415 海康威视 / 600519 贵州茅台 / 000776 广发证券）。"}
            weighted_score = score_bundle["weighted_score"]
            signal = "hold"
            if weighted_score >= strategy_cfg["thresholds"]["enter"] and shares == 0:
                signal = "buy"
            elif weighted_score <= strategy_cfg["thresholds"]["reduce"] and shares > 0:
                signal = "sell"

            strategy_snapshots.append(
                {
                    "date": trade_date.isoformat(),
                    "execution_date": trade_dates[index + 1].isoformat() if index + 1 < len(trade_dates) and signal != "hold" else None,
                    "weighted_score": weighted_score,
                    "quality": score_bundle["quality"],
                    "valuation": score_bundle["valuation"],
                    "growth": score_bundle["growth"],
                    "trend": score_bundle["trend"],
                    "risk": score_bundle["risk"],
                    "signal": signal,
                }
            )
            if signal != "hold" and index + 1 < len(trade_dates):
                pending_order = {
                    "signal": signal,
                    "weighted_score": weighted_score,
                    "signal_date": trade_date.isoformat(),
                }

            current_equity = cash + shares * price.close

        equity_curve.append(
            {
                "date": trade_date.isoformat(),
                "equity": round(current_equity, 2),
                "benchmark": round(benchmark_equity, 2),
            }
        )

        if index > 0:
            month = trade_date.strftime("%Y-%m")
            daily_return = (current_equity - prev_equity) / prev_equity if prev_equity else 0
            daily_benchmark = (benchmark_equity - prev_benchmark) / prev_benchmark if prev_benchmark else 0
            if not monthly_returns or monthly_returns[-1]["month"] != month:
                if monthly_returns:
                    monthly_returns[-1]["excess_return"] = round(monthly_returns[-1]["strategy_return"] - monthly_returns[-1]["benchmark_return"], 2)
                monthly_returns.append({"month": month, "strategy_return": round(daily_return * 100, 2), "benchmark_return": round(daily_benchmark * 100, 2), "excess_return": 0})
            else:
                current_strategy = monthly_returns[-1]["strategy_return"] / 100
                current_benchmark = monthly_returns[-1]["benchmark_return"] / 100
                monthly_returns[-1]["strategy_return"] = round((1 + current_strategy) * (1 + daily_return) * 100 - 100, 2)
                monthly_returns[-1]["benchmark_return"] = round((1 + current_benchmark) * (1 + daily_benchmark) * 100 - 100, 2)
        prev_equity = current_equity
        prev_benchmark = benchmark_equity

    if monthly_returns:
        monthly_returns[-1]["excess_return"] = round(monthly_returns[-1]["strategy_return"] - monthly_returns[-1]["benchmark_return"], 2)

    final_equity = equity_curve[-1]["equity"]
    final_benchmark = equity_curve[-1]["benchmark"]
    total_return = (final_equity - initial_capital) / initial_capital
    benchmark_return = (final_benchmark - initial_capital) / initial_capital
    period_days = max((trade_dates[-1] - trade_dates[0]).days, 1)
    annual_return = (1 + total_return) ** (365 / period_days) - 1
    equity_values = [point["equity"] for point in equity_curve]
    daily_returns = [(equity_values[i] - equity_values[i - 1]) / equity_values[i - 1] for i in range(1, len(equity_values)) if equity_values[i - 1] > 0]
    sharpe = (np.mean(daily_returns) / np.std(daily_returns) * np.sqrt(252)) if daily_returns and np.std(daily_returns) > 0 else 0.0
    sell_trades = [item for item in trade_log if item["action"] == "SELL"]
    win_rate = len([item for item in sell_trades if item.get("pnl", 0) > 0]) / len(sell_trades) if sell_trades else 0.0

    max_dd = _max_drawdown(equity_values)
    _metrics, _risk = _compute_risk_metrics(equity_values, benchmark_curve, daily_returns, total_return, benchmark_return, max_dd, annual_return)

    return {
        "user_visible_message": "研究测算 / 非实盘 / 不代表未来收益",
        "stock_code": stock.symbol,
        "stock_name": stock.name,
        "market": stock.market,
        "strategy_id": strategy_cfg["strategy_id"],
        "strategy_name": strategy_cfg["name"],
        "rebalance_frequency": rebalance,
        "total_return": round(total_return * 100, 2),
        "annual_return": round(annual_return * 100, 2),
        "benchmark_return": round(benchmark_return * 100, 2),
        "excess_return": round((total_return - benchmark_return) * 100, 2),
        "max_drawdown": round(max_dd * 100, 2),
        "sharpe_ratio": round(sharpe, 2),
        "win_rate": round(win_rate * 100, 2),
        "total_trades": len(trade_log),
        "metrics": _metrics,
        "risk": _risk,
        "equity_curve": equity_curve,
        "benchmark_curve": [{"date": point["date"], "value": point["benchmark"]} for point in equity_curve],
        "monthly_returns": monthly_returns,
        "trade_log": trade_log,
        "strategy_snapshot": strategy_snapshots,
        "strategy_config": strategy_cfg,
        "method_version": BACKTEST_METHOD_VERSION,
        "execution_assumption": "T日收盘形成信号，T+1下一可用交易日开盘成交并计入滑点和费用",
        "cache_key": None,
    }


def simulate_portfolio(db: Session, holdings: list[dict]) -> dict:
    if not holdings:
        return {"error": "持仓列表为空"}

    positions = []
    total_invested = 0.0
    earliest_date = None

    for holding in holdings:
        stock = db.query(Stock).filter(Stock.symbol == holding["symbol"]).first()
        if not stock:
            return {"error": f"未找到股票 {holding['symbol']}"}
        buy_date = date.fromisoformat(holding["buy_date"])
        earliest_date = buy_date if earliest_date is None else min(earliest_date, buy_date)
        buy_price_row = db.query(DailyPrice).filter(DailyPrice.stock_id == stock.id, DailyPrice.trade_date >= buy_date).order_by(DailyPrice.trade_date.asc()).first()
        if not buy_price_row:
            return {"error": f"{holding['symbol']} 在 {holding['buy_date']} 附近无价格数据"}
        cost = buy_price_row.close * holding["shares"]
        total_invested += cost
        positions.append(
            {
                "symbol": stock.symbol,
                "name": stock.name,
                "stock_id": stock.id,
                "buy_date": str(buy_price_row.trade_date),
                "buy_price": round(buy_price_row.close, 2),
                "shares": holding["shares"],
                "cost": round(cost, 2),
            }
        )

    prices = (
        db.query(DailyPrice)
        .filter(DailyPrice.stock_id.in_([item["stock_id"] for item in positions]), DailyPrice.trade_date >= earliest_date)
        .order_by(DailyPrice.trade_date.asc())
        .all()
    )
    date_map = {}
    for price in prices:
        date_map.setdefault(price.trade_date, {})[price.stock_id] = price
    trade_dates = sorted(date_map.keys())
    equity_curve = []
    monthly_returns = []
    prev_equity = total_invested

    for trade_date in trade_dates:
        current_value = 0.0
        for position in positions:
            current_price = date_map.get(trade_date, {}).get(position["stock_id"])
            if current_price and trade_date >= date.fromisoformat(position["buy_date"]):
                current_value += current_price.close * position["shares"]
            else:
                current_value += position["cost"]
        equity_curve.append({"date": trade_date.isoformat(), "equity": round(current_value, 2), "benchmark": round(total_invested, 2)})
        if len(equity_curve) > 1:
            month = trade_date.strftime("%Y-%m")
            daily_return = (current_value - prev_equity) / prev_equity if prev_equity else 0
            if not monthly_returns or monthly_returns[-1]["month"] != month:
                monthly_returns.append({"month": month, "strategy_return": round(daily_return * 100, 2), "benchmark_return": 0, "excess_return": round(daily_return * 100, 2)})
            else:
                current_strategy = monthly_returns[-1]["strategy_return"] / 100
                monthly_returns[-1]["strategy_return"] = round((1 + current_strategy) * (1 + daily_return) * 100 - 100, 2)
                monthly_returns[-1]["excess_return"] = monthly_returns[-1]["strategy_return"]
        prev_equity = current_value

    current_value = equity_curve[-1]["equity"] if equity_curve else total_invested
    total_return = (current_value - total_invested) / total_invested * 100 if total_invested > 0 else 0
    return {
        "total_invested": round(total_invested, 2),
        "current_value": round(current_value, 2),
        "total_return": round(total_return, 2),
        "total_pnl": round(current_value - total_invested, 2),
        "benchmark_return": 0,
        "excess_return": round(total_return, 2),
        "holdings": positions,
        "equity_curve": equity_curve,
        "monthly_returns": monthly_returns,
    }
