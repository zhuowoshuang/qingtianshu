"""
批量评分脚本 - 对所有有价格数据的股票进行评分和生成信号
运行方式: python -m app.batch_score
"""
from __future__ import annotations

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import date
from app.db.session import SessionLocal
from app.models.stock import Stock
from app.models.daily_price import DailyPrice
from app.models.financial_metric import FinancialMetric
from app.models.technical_indicator import TechnicalIndicator
from app.models.stock_score import StockScore
from app.models.trade_signal import TradeSignal
from app.services.scoring import (
    _latest_financial_for_stock,
    calculate_growth_score,
    calculate_quality_score,
    calculate_risk_score,
    calculate_trend_score,
    calculate_valuation_score,
    get_rating,
)
from app.services.signal import determine_signal_type, calculate_position, calculate_prices
from app.core.constants import SignalStatus
from sqlalchemy import func

# ──────────────────────────────────────────────────────────────────
# 价格驱动评分：无财务数据时基于行情推算各维度评分
# 抽离为模块级函数便于单测；阈值固化在此处，避免散落在 batch_score() 内联
# ──────────────────────────────────────────────────────────────────

def _lookback_best_metrics(history_desc: list) -> dict:
    """从 30 条降序历史价格中提取最佳 PE/PB/市值/换手率/股息率。

    最新记录可能仅含 OHLCV，基本面字段需在稍早记录中回看取首个有效值。
    """
    best_pe = next((float(p.pe) for p in history_desc if p.pe is not None and p.pe > 0), None)
    best_pb = next((float(p.pb) for p in history_desc if p.pb is not None and p.pb > 0), None)
    best_mc = None
    for p in history_desc:
        mc = getattr(p, "market_cap", None)
        if mc is not None and mc > 0:
            best_mc = float(mc)
            break
    best_turn = next(
        (
            float(getattr(p, "turnover_rate", 0) or 0)
            for p in history_desc
            if getattr(p, "turnover_rate", None) and getattr(p, "turnover_rate", 0) > 0
        ),
        None,
    )
    best_div = next(
        (
            float(getattr(p, "dividend_yield", 0) or 0)
            for p in history_desc
            if getattr(p, "dividend_yield", None) and getattr(p, "dividend_yield", 0) >= 0
        ),
        None,
    )
    return {"pe": best_pe, "pb": best_pb, "mc": best_mc, "turn": best_turn, "div": best_div}


def _price_driven_quality(best: dict) -> tuple[float, list[dict]]:
    """质量评分 (max 30): PE/PB 等级 + 市值规模 + 流动性。"""
    pe, pb, mc, turn = best["pe"], best["pb"], best["mc"], best["turn"]
    score = 0.0
    parts: list[str] = []
    if pe is not None and pe > 0:
        if pe <= 12:
            score += 10; parts.append(f"PE{pe:.0f}低估优质")
        elif pe <= 20:
            score += 7; parts.append(f"PE{pe:.0f}合理")
        elif pe <= 35:
            score += 6; parts.append(f"PE{pe:.0f}适中")
        elif pe <= 60:
            score += 3; parts.append(f"PE{pe:.0f}略高")
        elif pe <= 100:
            score += 1; parts.append("PE偏高")
        else:
            parts.append("PE极高")
    else:
        score += 6; parts.append("PE数据缺")
    if pb is not None and pb > 0:
        if pb <= 1.5:
            score += 8; parts.append(f"PB{pb:.1f}低")
        elif pb <= 3:
            score += 6; parts.append(f"PB{pb:.1f}合理")
        elif pb <= 6:
            score += 3; parts.append(f"PB{pb:.1f}略高")
        elif pb <= 10:
            score += 1; parts.append("PB偏高")
    else:
        score += 4
    if mc is not None and mc > 0:
        mv_yi = mc / 1e8  # 转为亿元
        if mv_yi >= 1000:
            score += 8; parts.append(f"大盘({mv_yi:.0f}亿)")
        elif mv_yi >= 300:
            score += 6; parts.append(f"中盘({mv_yi:.0f}亿)")
        elif mv_yi >= 100:
            score += 5; parts.append(f"中小盘({mv_yi:.0f}亿)")
        elif mv_yi >= 30:
            score += 3; parts.append(f"小盘({mv_yi:.0f}亿)")
        else:
            score += 1; parts.append(f"微小盘({mv_yi:.0f}亿)")
    else:
        score += 2
    if turn is not None and turn > 0:
        if 1 <= turn <= 8:
            score += 4; parts.append("流动性适中")
        elif turn > 0.3:
            score += 2; parts.append("有流动性")
    else:
        score += 2
    score = min(30, score)
    return score, [{"item": "质量(行情推算)", "value": " ".join(parts),
                    "score": score, "max": 30, "status": "基于行情数据推算"}]


def _price_driven_valuation(best: dict) -> tuple[float, list[dict]]:
    """估值评分 (max 20): PE/PB + 股息率。"""
    pe, pb, div = best["pe"], best["pb"], best["div"]
    score = 0.0
    parts: list[str] = []
    if pe is not None and pe > 0:
        if pe <= 12:
            score += 10; parts.append("PE深度低估")
        elif pe <= 18:
            score += 8; parts.append("PE低估")
        elif pe <= 25:
            score += 6; parts.append("PE合理估值")
        elif pe <= 40:
            score += 4; parts.append("PE略高")
        elif pe <= 60:
            score += 2; parts.append("PE偏高")
        else:
            parts.append("PE极高")
    else:
        score += 5
    if pb is not None and pb > 0:
        if pb <= 1.2:
            score += 6; parts.append("PB破净边缘")
        elif pb <= 2:
            score += 4; parts.append("PB低估值")
        elif pb <= 4:
            score += 3; parts.append("PB合理")
        elif pb <= 8:
            score += 1; parts.append("PB略高")
    else:
        score += 3
    if div is not None and div > 0:
        if div >= 4:
            score += 4; parts.append(f"高股息{div:.1f}%")
        elif div >= 2:
            score += 3; parts.append(f"中等股息{div:.1f}%")
        elif div >= 0.5:
            score += 1; parts.append("有分红")
    score = min(20, score)
    return score, [{"item": "估值(行情推算)", "value": " ".join(parts),
                    "score": score, "max": 20, "status": "基于行情数据推算"}]


def _price_driven_growth(recent_closes: list[float]) -> tuple[float, list[dict]]:
    """成长评分 (max 20): 5/20/60 日价格动量替代财务增长。"""
    score = 0.0
    parts: list[str] = []
    if len(recent_closes) >= 6:
        latest_c = recent_closes[-1]
        ret_5 = (latest_c - recent_closes[-6]) / recent_closes[-6] * 100 if recent_closes[-6] > 0 else 0
        if ret_5 > 5:
            score += 6; parts.append(f"5日强({ret_5:.1f}%)")
        elif ret_5 > 2:
            score += 4; parts.append(f"5日偏强({ret_5:.1f}%)")
        elif ret_5 > 0:
            score += 2; parts.append("5日微涨")
        else:
            parts.append("5日偏弱")
    if len(recent_closes) >= 21:
        latest_c = recent_closes[-1]
        ret_20 = (latest_c - recent_closes[-21]) / recent_closes[-21] * 100 if recent_closes[-21] > 0 else 0
        if ret_20 > 15:
            score += 8; parts.append(f"20日强势({ret_20:.1f}%)")
        elif ret_20 > 8:
            score += 6; parts.append(f"20日走强({ret_20:.1f}%)")
        elif ret_20 > 2:
            score += 4; parts.append(f"20日温和({ret_20:.1f}%)")
        elif ret_20 > -5:
            score += 2; parts.append("20日横盘")
        else:
            parts.append("20日走弱")
    if len(recent_closes) >= 41:
        latest_c = recent_closes[-1]
        ret_60 = (latest_c - recent_closes[-41]) / recent_closes[-41] * 100 if recent_closes[-41] > 0 else 0
        if ret_60 > 20:
            score += 6; parts.append("60日强势")
        elif ret_60 > 10:
            score += 4; parts.append("60日走强")
        elif ret_60 > 0:
            score += 2; parts.append("60日偏正")
        else:
            parts.append("60日偏弱")
    if not parts:
        score = 4; parts.append("动量数据不足")
    score = min(20, score)
    return score, [{"item": "成长(动量推算)", "value": " ".join(parts),
                    "score": score, "max": 20, "status": "基于行情动量推算"}]


def _price_driven_trend(
    latest_price, recent_closes: list[float], pct_chg: float | None, tech
) -> tuple[float, list[dict]]:
    """趋势评分 (max 20): 技术指标优先，缺失时基于价格 MA/动量/量价推算。"""
    trend_score, trend_details = calculate_trend_score(latest_price, tech) if tech else (0, [])
    if tech:
        return trend_score, trend_details
    score = 5.0  # 基础分
    parts: list[str] = []
    if len(recent_closes) >= 20:
        ma5 = sum(recent_closes[-5:]) / 5 if len(recent_closes) >= 5 else 0
        ma20 = sum(recent_closes[-20:]) / 20
        latest_c = recent_closes[-1]
        if latest_c > ma20 and ma5 > ma20:
            score += 7; parts.append("价格>MA20偏多")
        elif latest_c > ma20:
            score += 5; parts.append("价格>MA20")
        elif latest_c > ma20 * 0.95:
            score += 3; parts.append("价格接近MA20")
        else:
            parts.append("价格<MA20偏弱")
        if len(recent_closes) >= 10:
            ret_10 = (latest_c - recent_closes[-10]) / recent_closes[-10] * 100 if recent_closes[-10] > 0 else 0
            if ret_10 > 5:
                score += 5; parts.append("短期偏强")
            elif ret_10 > 0:
                score += 3; parts.append("短期稳定")
        if pct_chg is not None and latest_price.volume is not None and pct_chg > 0:
            score += 3; parts.append("量价配合")
    score = min(20, score)
    return score, [{"item": "趋势(行情推算)", "value": " ".join(parts) if parts else "基于价格趋势",
                    "score": score, "max": 20, "status": "基于行情趋势推算"}]


def _price_driven_risk(
    recent_closes: list[float], best: dict, pct_chg: float | None
) -> tuple[float, list[dict]]:
    """风险评分 (max 10): 波动率 + PE 区间 + 日内稳定性。"""
    score = 5.0  # 基础分
    parts: list[str] = []
    if len(recent_closes) >= 15:
        daily_rets = []
        for i in range(1, len(recent_closes)):
            if recent_closes[i - 1] > 0:
                daily_rets.append((recent_closes[i] - recent_closes[i - 1]) / recent_closes[i - 1])
        if len(daily_rets) >= 10:
            mean_ret = sum(daily_rets) / len(daily_rets)
            variance = sum((r - mean_ret) ** 2 for r in daily_rets) / (len(daily_rets) - 1) if len(daily_rets) > 1 else 0
            daily_vol = variance ** 0.5
            if daily_vol < 0.015:
                score += 4; parts.append(f"低波动({daily_vol*100:.1f}%)")
            elif daily_vol < 0.025:
                score += 3; parts.append("中波动")
            elif daily_vol < 0.04:
                score += 1; parts.append("较高波动")
            else:
                parts.append("高波动")
    pe = best["pe"]
    if pe is not None and 8 <= pe <= 50:
        score += 1; parts.append("PE区间安全")
    if pct_chg is not None and abs(pct_chg) <= 5:
        score += 1
    score = min(10, score)
    return score, [{"item": "风险(行情推算)", "value": " ".join(parts) if parts else "基于波动率",
                    "score": score, "max": 10, "status": "基于行情波动推算"}]


def batch_score():
    """对所有有价格数据的股票进行评分"""
    db = SessionLocal()
    today = date.today()

    print("=" * 60)
    print("批量评分脚本")
    print("=" * 60)

    # 获取所有有最新价格数据的股票
    latest_price_subq = (
        db.query(
            DailyPrice.stock_id,
            func.max(DailyPrice.trade_date).label("max_date")
        )
        .group_by(DailyPrice.stock_id)
        .subquery()
    )

    stocks_with_prices = (
        db.query(Stock)
        .join(latest_price_subq, Stock.id == latest_price_subq.c.stock_id)
        .filter(Stock.status == "ACTIVE")
        .all()
    )

    print(f"找到 {len(stocks_with_prices)} 只有价格数据的股票")

    scored = 0
    signals = 0
    errors = 0

    for stock in stocks_with_prices:
        try:
            # 获取最新价格
            latest_price = (
                db.query(DailyPrice)
                .filter(DailyPrice.stock_id == stock.id)
                .order_by(DailyPrice.trade_date.desc())
                .first()
            )
            if not latest_price:
                continue

            # 获取最新财务数据
            financial = _latest_financial_for_stock(db, stock.id)

            # 获取最新技术指标
            tech = (
                db.query(TechnicalIndicator)
                .filter(TechnicalIndicator.stock_id == stock.id)
                .order_by(TechnicalIndicator.trade_date.desc())
                .first()
            )

            # 计算评分 — 当财务数据缺失时，基于价格数据计算可用维度
            # 计算涨跌幅（DailyPrice 无 change_pct 字段，需手动计算）
            pct_chg = None
            if latest_price.close is not None and latest_price.pre_close is not None and latest_price.pre_close != 0:
                pct_chg = (latest_price.close - latest_price.pre_close) / latest_price.pre_close * 100

            # 回看 60 条降序历史价格：前 30 条用于最佳基本面回看，全 60 条用于动量/波动计算
            # 合并原两次近重复查询（lookback 30 + recent 60）为一次
            history_desc = (
                db.query(DailyPrice)
                .filter(DailyPrice.stock_id == stock.id)
                .order_by(DailyPrice.trade_date.desc())
                .limit(60)
                .all()
            )
            best = _lookback_best_metrics(history_desc[:30])
            recent_closes = [float(p.close) for p in reversed(history_desc) if p.close is not None]

            if financial:
                quality_score, quality_details = calculate_quality_score(financial)
                valuation_score, valuation_details = calculate_valuation_score(latest_price, financial)
                growth_score, growth_details = calculate_growth_score(financial)
                risk_score, risk_details = calculate_risk_score(financial, latest_price)
                trend_score, trend_details = calculate_trend_score(latest_price, tech) if tech else (0, [])
            else:
                # 价格驱动评分：无财务数据时基于行情推算（阈值固化在 _price_driven_* 函数中）
                quality_score, quality_details = _price_driven_quality(best)
                valuation_score, valuation_details = _price_driven_valuation(best)
                growth_score, growth_details = _price_driven_growth(recent_closes)
                trend_score, trend_details = _price_driven_trend(latest_price, recent_closes, pct_chg, tech)
                risk_score, risk_details = _price_driven_risk(recent_closes, best, pct_chg)

            total_score = quality_score + valuation_score + growth_score + trend_score + risk_score
            rating = get_rating(total_score)

            # 生成评分理由
            reason_parts = []
            if quality_score > 0:
                reason_parts.append(f"质量{quality_score:.0f}")
            if valuation_score > 0:
                reason_parts.append(f"估值{valuation_score:.0f}")
            if growth_score > 0:
                reason_parts.append(f"成长{growth_score:.0f}")
            if trend_score > 0:
                reason_parts.append(f"趋势{trend_score:.0f}")
            if risk_score > 0:
                reason_parts.append(f"风险{risk_score:.0f}")
            reason = " ".join(reason_parts) if reason_parts else "数据不足"

            # 保存评分（更新或插入）
            existing_score = db.query(StockScore).filter(
                StockScore.stock_id == stock.id,
                StockScore.score_date == today
            ).first()

            if existing_score:
                existing_score.total_score = total_score
                existing_score.quality_score = quality_score
                existing_score.valuation_score = valuation_score
                existing_score.growth_score = growth_score
                existing_score.trend_score = trend_score
                existing_score.risk_score = risk_score
                existing_score.rating = rating
                existing_score.reason_summary = reason
                existing_score.score_source = "real_calculated"
            else:
                score = StockScore(
                    stock_id=stock.id,
                    score_date=today,
                    total_score=total_score,
                    quality_score=quality_score,
                    valuation_score=valuation_score,
                    growth_score=growth_score,
                    trend_score=trend_score,
                    risk_score=risk_score,
                    rating=rating,
                    reason_summary=reason,
                    score_source="real_calculated",
                )
                db.add(score)
            scored += 1

            # 生成交易信号
            # 创建临时 StockScore 对象用于信号判断
            temp_score = StockScore(
                total_score=total_score,
                quality_score=quality_score,
                valuation_score=valuation_score,
                growth_score=growth_score,
                trend_score=trend_score,
                risk_score=risk_score,
                rating=rating,
            )
            signal_type, signal_strength, logic_text = determine_signal_type(temp_score)
            if signal_type:
                entry_price, target_price, stop_loss = calculate_prices(latest_price, signal_type)
                position = calculate_position(signal_type, signal_strength)

                logic = {
                    "total_score": total_score,
                    "reason": reason,
                }

                # 保存信号（更新或插入）
                existing_signal = db.query(TradeSignal).filter(
                    TradeSignal.stock_id == stock.id,
                    TradeSignal.signal_date == today
                ).first()

                if existing_signal:
                    existing_signal.signal_type = signal_type
                    existing_signal.signal_strength = signal_strength
                    existing_signal.signal_source = "real_calculated"
                    existing_signal.suggested_position = position
                    existing_signal.entry_price = entry_price
                    existing_signal.target_price = target_price
                    existing_signal.stop_loss_price = stop_loss
                    existing_signal.logic_json = logic
                else:
                    signal = TradeSignal(
                        stock_id=stock.id,
                        signal_date=today,
                        signal_type=signal_type,
                        signal_strength=signal_strength,
                        suggested_position=position,
                        entry_price=entry_price,
                        target_price=target_price,
                        stop_loss_price=stop_loss,
                        holding_period="中期" if signal_type in ("BUY", "ADD") else "短期",
                        logic_json=logic,
                        status=SignalStatus.ACTIVE,
                        signal_source="real_calculated",
                    )
                    db.add(signal)
                signals += 1

            # 每 100 只股票提交一次
            if scored % 100 == 0:
                db.commit()
                print(f"  已处理 {scored} 只股票...")

        except Exception as e:
            errors += 1
            print(f"  ERROR {stock.symbol}: {e}")
            db.rollback()
            continue

    db.commit()
    db.close()

    print(f"\n完成！")
    print(f"  评分: {scored} 只股票")
    print(f"  信号: {signals} 个交易信号")
    print(f"  错误: {errors} 个")

if __name__ == "__main__":
    batch_score()
