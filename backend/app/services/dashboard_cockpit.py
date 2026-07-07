"""
投研驾驶舱聚合服务
从本地 DB 计算行业情绪、涨跌排行、优先关注、样本观察
全部本地计算，不依赖外部 API
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.trade_signal import TradeSignal


def _sentiment_label(avg_ret: float, up_ratio: float) -> str:
    if avg_ret >= 5 and up_ratio >= 0.6:
        return "强势"
    if avg_ret >= 1:
        return "回暖"
    if avg_ret > -1:
        return "分化"
    return "承压"


def compute_sector_sentiment(db: Session, days: int = 5) -> dict[str, Any]:
    """从本地 DB 计算行业情绪"""
    cutoff = date.today() - timedelta(days=days + 3)
    industries = (
        db.query(Stock.industry, func.count().label("cnt"))
        .filter(Stock.market == "A_SHARE", Stock.industry.isnot(None), Stock.industry != "")
        .group_by(Stock.industry)
        .having(func.count() >= 3)
        .order_by(func.count().desc())
        .limit(20)
        .all()
    )
    results = []
    for ind_name, cnt in industries:
        stocks = db.query(Stock).filter(Stock.industry == ind_name, Stock.market == "A_SHARE").all()
        stock_ids = [s.id for s in stocks]
        returns = []
        up_count = 0
        down_count = 0
        for sid in stock_ids:
            prices = (
                db.query(DailyPrice.close)
                .filter(DailyPrice.stock_id == sid, DailyPrice.trade_date >= cutoff)
                .order_by(DailyPrice.trade_date.desc())
                .limit(days + 1)
                .all()
            )
            closes = [p[0] for p in prices if p[0] and p[0] > 0]
            if len(closes) >= 2:
                ret = (closes[0] - closes[-1]) / closes[-1] * 100
                returns.append(ret)
                if ret > 0:
                    up_count += 1
                else:
                    down_count += 1
        if returns:
            avg_ret = sum(returns) / len(returns)
            up_ratio = up_count / len(returns) if returns else 0
            label = _sentiment_label(avg_ret, up_ratio)
            sample_q = "normal" if len(returns) >= 3 else ("limited" if len(returns) == 2 else "very_limited")
            results.append({
                "industry": ind_name,
                "stock_count": cnt,
                "sample_count": len(returns),
                "avg_5d_return": round(avg_ret, 2),
                "adjusted_return": round(avg_ret * min(1, len(returns) / 3), 2),
                "up_count": up_count,
                "down_count": down_count,
                "up_ratio": round(up_ratio, 2),
                "sentiment_label": label,
                "sampleQuality": sample_q,
                "warning": "样本仅1只，参考价值有限" if len(returns) == 1 else ("样本仅2只" if len(returns) == 2 else None),
                "source": "local_db",
            })

    results.sort(key=lambda x: (x["adjusted_return"] if x["sample_count"] < 3 else x["avg_5d_return"]), reverse=True)

    # 分布统计
    distribution = {"强势": 0, "回暖": 0, "分化": 0, "承压": 0}
    for r in results:
        distribution[r["sentiment_label"]] = distribution.get(r["sentiment_label"], 0) + 1

    # 全市场温度
    all_returns = []
    all_up = 0
    for r in results:
        all_returns.extend([r["avg_5d_return"]] * r["sample_count"])
        all_up += r["up_count"]
    market_temp = "未知"
    if all_returns:
        avg_all = sum(all_returns) / len(all_returns)
        if avg_all >= 3:
            market_temp = "偏暖"
        elif avg_all >= 0:
            market_temp = "中性偏暖"
        elif avg_all >= -3:
            market_temp = "中性偏冷"
        else:
            market_temp = "偏冷"

    return {
        "mainline_sectors": results[:5],
        "industry_distribution": [{"label": k, "count": v} for k, v in distribution.items()],
        "market_temperature": {
            "label": market_temp,
            "up_ratio": round(all_up / sum(r["sample_count"] for r in results), 2) if results else 0,
        },
        "industry_count": len(results),
        "total_sample_stocks": sum(r["sample_count"] for r in results),
        "source": "local_db",
    }


def compute_short_rankings(db: Session) -> dict[str, Any]:
    """从本地 DB 计算 3 日/5 日涨跌排行。
    使用最近交易日 close 与 N 个交易日前 close 对比，严格过滤涨跌方向。
    """
    result = {}

    for period_days, key in [(3, "gainers3d"), (5, "gainers5d")]:
        required_bars = period_days + 1
        # 取每只 A 股最近 required_bars 个交易日 close
        q = db.execute(text("""
            SELECT s.symbol, s.name, s.industry, s.id as sid
            FROM stocks s
            WHERE s.market = 'A_SHARE' AND s.status = 'ACTIVE'
        """))
        all_candidates = q.fetchall()

        items = []
        for row in all_candidates:
            symbol, name, industry, sid = row
            prices = (
                db.query(DailyPrice.trade_date, DailyPrice.close)
                .filter(DailyPrice.stock_id == sid, DailyPrice.close.isnot(None))
                .order_by(DailyPrice.trade_date.desc())
                .limit(required_bars)
                .all()
            )
            if len(prices) < required_bars:
                continue
            closes = [p[1] for p in prices]
            if closes[0] <= 0 or closes[-1] <= 0:
                continue
            change_pct = (closes[0] - closes[-1]) / closes[-1] * 100
            # 起止日期：prices[0]=最近交易日(endDate)，prices[-1]=N 个交易日前(startDate)
            end_date = str(prices[0][0]) if prices[0][0] else None
            start_date = str(prices[-1][0]) if prices[-1][0] else None
            items.append({
                "rank": 0,
                "symbol": symbol,
                "name": name,
                "changePct": round(change_pct, 2),
                "industry": industry or "未分类",
                "scope": "local_sample",
                "window": f"{period_days}_trading_days",
                "price_count": len(prices),
                "startDate": start_date,
                "endDate": end_date,
            })

        sample_size = len(items)
        gainers = sorted([i for i in items if i["changePct"] > 0], key=lambda x: x["changePct"], reverse=True)[:3]
        for i, item in enumerate(gainers):
            item["rank"] = i + 1
        result[key] = gainers
        # 涨幅榜空时附 message（避免前端空白）
        if not gainers:
            result[f"{key}_message"] = "样本内暂无上涨股票"

        losers = sorted([i for i in items if i["changePct"] < 0], key=lambda x: x["changePct"])[:3]
        for i, item in enumerate(losers):
            item["rank"] = i + 1
        loser_key = f"losers{period_days}d"
        result[loser_key] = losers
        # 跌幅榜空时附 message（避免前端空白）
        if not losers:
            result[f"{loser_key}_message"] = "样本内暂无下跌股票"

        # meta
        result[f"meta_{key}"] = {
            "windowTradingDays": period_days,
            "requiredBars": required_bars,
            "sampleSize": sample_size,
            "message": "样本内暂无上涨股票" if not gainers else None,
        }
        result[f"meta_{loser_key}"] = {
            "windowTradingDays": period_days,
            "requiredBars": required_bars,
            "sampleSize": sample_size,
            "message": "样本内暂无下跌股票" if not losers else None,
        }

    return result


def compute_short_rankings(db: Session) -> dict[str, Any]:
    """基于交易日窗口计算短线排行，并过滤异常样本。"""
    result: dict[str, Any] = {}
    abnormal_items: list[dict[str, Any]] = []
    latest_trade_date = db.query(func.max(DailyPrice.trade_date)).scalar()

    q = db.execute(text("""
        SELECT s.symbol, s.name, s.industry, s.id as sid
        FROM stocks s
        WHERE s.market = 'A_SHARE' AND s.status = 'ACTIVE'
    """))
    all_candidates = q.fetchall()

    def append_abnormal(
        *,
        symbol: str,
        name: str,
        industry: str | None,
        period_days: int,
        price_count: int,
        reason: str,
        start_close: float | None = None,
        end_close: float | None = None,
        change_pct: float | None = None,
        max_gap_days: int | None = None,
        start_date: Any = None,
        end_date: Any = None,
    ) -> None:
        abnormal_items.append({
            "rank": 0,
            "symbol": symbol,
            "name": name,
            "changePct": round(change_pct, 2) if change_pct is not None else None,
            "industry": industry or "未分类",
            "scope": "local_sample",
            "window": f"{period_days}_trading_days",
            "price_count": price_count,
            "startDate": str(start_date) if start_date else None,
            "endDate": str(end_date) if end_date else None,
            "abnormalReason": reason,
            "startClose": start_close,
            "endClose": end_close,
            "maxGapDays": max_gap_days,
        })

    for period_days, key in [(3, "gainers3d"), (5, "gainers5d")]:
        required_bars = period_days + 1
        items: list[dict[str, Any]] = []

        for symbol, name, industry, sid in all_candidates:
            prices = (
                db.query(DailyPrice.trade_date, DailyPrice.close)
                .filter(DailyPrice.stock_id == sid, DailyPrice.close.isnot(None))
                .order_by(DailyPrice.trade_date.desc())
                .limit(required_bars)
                .all()
            )
            if len(prices) < required_bars:
                append_abnormal(
                    symbol=symbol,
                    name=name,
                    industry=industry,
                    period_days=period_days,
                    price_count=len(prices),
                    reason="交易日数量不足",
                )
                continue

            closes = [price[1] for price in prices]
            end_close = closes[0]
            start_close = closes[-1]
            end_date = prices[0][0]
            start_date = prices[-1][0]

            if any(close <= 0 for close in closes):
                append_abnormal(
                    symbol=symbol,
                    name=name,
                    industry=industry,
                    period_days=period_days,
                    price_count=len(prices),
                    reason="价格无效",
                    start_close=start_close,
                    end_close=end_close,
                    start_date=start_date,
                    end_date=end_date,
                )
                continue

            if start_close < 1 or end_close < 1:
                append_abnormal(
                    symbol=symbol,
                    name=name,
                    industry=industry,
                    period_days=period_days,
                    price_count=len(prices),
                    reason="低价异常",
                    start_close=start_close,
                    end_close=end_close,
                    start_date=start_date,
                    end_date=end_date,
                )
                continue

            max_gap_days = max(
                (prices[idx][0] - prices[idx + 1][0]).days
                for idx in range(len(prices) - 1)
            )
            if max_gap_days > 10:
                append_abnormal(
                    symbol=symbol,
                    name=name,
                    industry=industry,
                    period_days=period_days,
                    price_count=len(prices),
                    reason="交易日间隔异常",
                    start_close=start_close,
                    end_close=end_close,
                    max_gap_days=max_gap_days,
                    start_date=start_date,
                    end_date=end_date,
                )
                continue

            change_pct = (end_close - start_close) / start_close * 100
            if abs(change_pct) > 30:
                append_abnormal(
                    symbol=symbol,
                    name=name,
                    industry=industry,
                    period_days=period_days,
                    price_count=len(prices),
                    reason="极端波动待核验",
                    start_close=start_close,
                    end_close=end_close,
                    change_pct=change_pct,
                    max_gap_days=max_gap_days,
                    start_date=start_date,
                    end_date=end_date,
                )
                continue

            items.append({
                "rank": 0,
                "symbol": symbol,
                "name": name,
                "changePct": round(change_pct, 2),
                "industry": industry or "未分类",
                "scope": "local_sample",
                "window": f"{period_days}_trading_days",
                "price_count": len(prices),
                "startDate": str(start_date) if start_date else None,
                "endDate": str(end_date) if end_date else None,
            })

        sample_size = len(items)
        gainers = sorted((item for item in items if item["changePct"] > 0), key=lambda item: item["changePct"], reverse=True)[:3]
        for idx, item in enumerate(gainers, start=1):
            item["rank"] = idx
        result[key] = gainers
        if not gainers:
            result[f"{key}_message"] = "暂无符合条件样本"

        losers = sorted((item for item in items if item["changePct"] < 0), key=lambda item: item["changePct"])[:3]
        for idx, item in enumerate(losers, start=1):
            item["rank"] = idx
        loser_key = f"losers{period_days}d"
        result[loser_key] = losers
        if not losers:
            result[f"{loser_key}_message"] = "暂无符合条件样本"

        result[f"meta_{key}"] = {
            "windowTradingDays": period_days,
            "requiredBars": required_bars,
            "sampleSize": sample_size,
            "message": "暂无符合条件样本" if not gainers else None,
        }
        result[f"meta_{loser_key}"] = {
            "windowTradingDays": period_days,
            "requiredBars": required_bars,
            "sampleSize": sample_size,
            "message": "暂无符合条件样本" if not losers else None,
        }

    result["meta"] = {
        "windowMode": "trading_days",
        "filteredAbnormalCount": len(abnormal_items),
        "abnormalThresholdPct": 30,
        "minStartClose": 1,
        "maxGapDays": 10,
        "asOfDate": str(latest_trade_date) if latest_trade_date else None,
    }
    result["abnormal"] = abnormal_items
    return result


def _build_source_status(
    source: str,
    *,
    provider: str = "database",
    scope: str = "candidate_pool",
    is_realtime: bool = False,
    is_cached: bool = False,
    is_stale: bool = False,
    updated_at: str | None = None,
    message: str = "",
    missing_fields: list[str] | None = None,
) -> dict[str, Any]:
    """构造统一 item 级 sourceStatus 对象（本轮契约修复口径）。

    口径：
    - source 表示"数据来源类型"（real_calculated / database / cache / unavailable...）
    - scope 表示"数据范围"（candidate_pool / watchlist / single_stock / unavailable...）
    - candidate_pool 永远放 scope，不放 source
    - updated_at 使用可解释的批次日期（meta.signal_date / signal_date），不用 date.today() 冒充
    """
    return {
        "source": source,
        "provider": provider,
        "scope": scope,
        "isRealtime": is_realtime,
        "isCached": is_cached,
        "isStale": is_stale,
        "updatedAt": updated_at,
        "message": message,
        "missingFields": missing_fields or [],
    }


# 已知 GBK→UTF-8 误存的中文乱码前缀映射（安全替换，不改内容含义）
_GARBLED_PREFIX_MAP = {
    "浼樺娍": "优势",
    "椋庨櫓": "风险",
    "浼樺娍:": "优势:",
    "椋庨櫓:": "风险:",
    "浼樺鍔": "优势",  # 变体
}


def _fix_garbled_prefix(text: str) -> str:
    """安全替换 reason_summary 中已知的 GBK 误存乱码前缀。只替换已知映射，不改动其余内容。"""
    if not text:
        return text
    fixed = text
    for bad, good in _GARBLED_PREFIX_MAP.items():
        if bad in fixed:
            fixed = fixed.replace(bad, good)
    return fixed


def build_observation_explanation(
    stock_score: StockScore | None,
    trade_signal: TradeSignal | None,
    signal_label: str | None = None,
) -> dict[str, Any]:
    """从 StockScore.reason_summary / TradeSignal / score 结构化生成观察理由 + 风险提醒。

    4 级优先级（PRD 任务 2）：
    1. reason_summary 含 `|` → 拆分优势/风险，reasonSource=stock_score_reason_summary
    2. reason_summary 单段 → observationReason=清洗全文，riskReminder=按 signal_label 生成保守提醒，reasonSource=derived_from_reason_summary
    3. 无 reason_summary 但有 score/signal → 结构化生成，reasonSource=derived_from_score_signal
    4. score=null → 数据说明，reasonSource=data_incomplete

    不调用外部模型，不编造风险，不生成投资建议。
    """
    missing: list[str] = []
    observation_reason: str | None = None
    risk_reminder: str | None = None
    reason_source = "fallback_empty"

    # score / label 提取（用于优先级 3/4）
    score_val: float | None = None
    if stock_score and stock_score.total_score is not None:
        score_val = round(stock_score.total_score, 1)
    label = signal_label or (trade_signal.signal_type if trade_signal else None)

    # 优先级 1+2：有 reason_summary
    if stock_score and stock_score.reason_summary:
        raw = stock_score.reason_summary.strip()
        # 优先级 1：含 | 分隔 → 拆分优势/风险
        if "|" in raw:
            parts = raw.split("|", 1)
            observation_reason = _fix_garbled_prefix(parts[0].strip())[:200]
            risk_reminder = _fix_garbled_prefix(parts[1].strip())[:200]
            reason_source = "stock_score_reason_summary"
        else:
            # 优先级 2：单段 → observationReason=全文，riskReminder=按 label 生成保守提醒
            observation_reason = _fix_garbled_prefix(raw)[:200]
            risk_reminder = _derive_conservative_risk(label, score_val)
            reason_source = "derived_from_reason_summary"
    elif score_val is not None or label is not None:
        # 优先级 3：无 reason_summary 但有 score/signal → 结构化生成
        if score_val is not None:
            observation_reason = f"该样本已进入真实评分链路，综合评分为 {score_val}，当前标签为 {label or '观察'}。"
        else:
            observation_reason = f"该样本已进入候选观察范围，当前标签为 {label or '观察'}，评分链路待补齐。"
            missing.append("score")
        risk_reminder = "当前结论仅反映模型观察状态，不代表正式投资结论，需结合估值、财务与技术指标继续观察。"
        reason_source = "derived_from_score_signal"
    else:
        # 优先级 4：score=null 且无 signal → 数据说明
        observation_reason = "该样本已进入候选观察范围，但评分链路尚未完整生成。"
        risk_reminder = "当前缺少评分或部分关键字段，暂不形成完整研究判断。"
        reason_source = "data_incomplete"
        missing.append("score")
        missing.append("reason_summary")

    return {
        "observationReason": observation_reason,
        "riskReminder": risk_reminder,
        "reasonSource": reason_source,
        "missingFields": missing,
    }


def _derive_conservative_risk(label: str | None, score_val: float | None) -> str:
    """根据 signal_label / score 生成一句保守风险提醒（不编造、不投顾）。"""
    if label in ("风险升高", "回避观察", "REDUCE", "SELL"):
        return "当前样本未进入正式正向信号，仍以风险观察和数据补齐为主，不代表积极信号。"
    if label in ("观察", "WATCH", "数据质量受限", "DATA_INSUFFICIENT"):
        return "当前样本处于观察状态，数据完整性待验证，结论需结合更多维度确认。"
    if score_val is not None and score_val < 50:
        return "当前观察分偏低，修复节奏可能较慢，需等待更明确的数据与趋势确认。"
    return "当前结论仅反映模型观察状态，不代表正式投资结论，需结合估值、财务与技术指标继续观察。"


def _stock_industry_fields(st: Stock) -> dict[str, Any]:
    """从 Stock 表取真实 industry/sector；concepts 无 DB 列，返回 [] 并标记缺失。

    禁止编造行业/概念。无数据时返回 null / []，由 missingFields 标记。
    """
    missing: list[str] = []
    industry = st.industry if st.industry and st.industry.strip() else None
    sector = st.sector if st.sector and st.sector.strip() else None
    # concepts 无 DB 列，始终缺失（待后续接入概念数据源）
    concepts: list[str] = []
    missing.append("concepts")
    if industry is None:
        missing.append("industry")
    if sector is None:
        missing.append("sector")
    return {
        "industry": industry,
        "sector": sector,
        "concepts": concepts,
        "missingFields": missing,
    }


def compute_priority_focus(db: Session, limit: int = 6) -> list[dict[str, Any]]:
    """从 real_calculated scores 选最高分样本（策略观察池）。

    契约（本轮修复）：
    - sourceStatus.source = real_calculated（数据来源），scope = candidate_pool（数据范围）
    - updatedAt 使用 meta.signal_date（评分批次日期），不用 date.today()
    - observationReason/riskReminder 来自 build_observation_explanation，不靠前端映射
    - score 永远来自后端真实评分，前端不应覆盖
    """
    from app.services.data_credibility import REAL_SCORE_SOURCE
    # 评分批次日期 = 最新行情交易日（可解释来源）
    latest_trade_date = db.query(func.max(DailyPrice.trade_date)).scalar()
    batch_date_str = str(latest_trade_date) if latest_trade_date else None

    scores = (
        db.query(StockScore, Stock)
        .join(Stock, StockScore.stock_id == Stock.id)
        .filter(StockScore.score_source == REAL_SCORE_SOURCE)
        .order_by(StockScore.total_score.desc())
        .limit(limit)
        .all()
    )
    items = []
    for sc, st in scores:
        ind_fields = _stock_industry_fields(st)
        expl = build_observation_explanation(sc, None, _signal_label(sc.rating))
        # 合并 missingFields：industry 缺失 + reason/risk 缺失 + updatedAt 缺失
        missing = list(ind_fields["missingFields"])
        missing.extend(expl["missingFields"])
        if batch_date_str is None:
            missing.append("updatedAt")
        items.append({
            "symbol": st.symbol,
            "name": st.name,
            "market": st.market,
            "score": round(sc.total_score, 1),
            "rating": sc.rating,
            "signal_label": _signal_label(sc.rating),
            "readiness_label": "真实数据完整",
            "primary_reason": (sc.reason_summary or "")[:60],
            "detail_url": f"/stocks/{st.symbol}",
            "source": "real_calculated",  # 旧字段，保留兼容
            "industry": ind_fields["industry"],
            "sector": ind_fields["sector"],
            "concepts": ind_fields["concepts"],
            "observationReason": expl["observationReason"],
            "riskReminder": expl["riskReminder"],
            "reasonSource": expl["reasonSource"],
            "sourceStatus": _build_source_status(
                "real_calculated",
                provider="model",
                scope="candidate_pool",
                updated_at=batch_date_str,
                message="基于已接入评分与候选池计算生成；更新时间为当前评分批次日期" if batch_date_str else "基于已接入评分与候选池计算生成；更新时间暂不可用",
                missing_fields=missing,
            ),
        })
    return items


def compute_sample_observation(db: Session) -> dict[str, Any]:
    """样本观察统计"""
    from app.models.financial_metric import FinancialMetric
    from app.models.technical_indicator import TechnicalIndicator
    from app.services.data_credibility import REAL_SCORE_SOURCE, DEMO_SCORE_SOURCE, REAL_SIGNAL_SOURCE
    real_count = db.query(StockScore).filter(StockScore.score_source == REAL_SCORE_SOURCE).count()
    demo_count = db.query(StockScore).filter(StockScore.score_source == DEMO_SCORE_SOURCE).count()
    real_signal_count = db.query(TradeSignal).filter(TradeSignal.signal_source == "real_calculated").count()
    risk_count = db.query(TradeSignal).filter(
        TradeSignal.signal_source == "real_calculated",
        TradeSignal.signal_type.in_(["REDUCE", "SELL", "DATA_INSUFFICIENT"]),
    ).count()

    # core ready: stocks with price + financial + technical
    core_ready = []
    if real_ids := [s[0] for s in db.query(StockScore.stock_id).filter(StockScore.score_source == "real_calculated").distinct().all()]:
        for sid in real_ids[:10]:
            st = db.query(Stock).get(sid)
            sc = db.query(StockScore).filter(StockScore.stock_id == sid, StockScore.score_source == "real_calculated").first()
            p = db.query(DailyPrice).filter(DailyPrice.stock_id == sid).count()
            f = db.query(FinancialMetric).filter(FinancialMetric.stock_id == sid).count()
            t = db.query(TechnicalIndicator).filter(TechnicalIndicator.stock_id == sid).count()
            if p >= 60 and f >= 1 and t >= 1 and sc:
                core_ready.append({
                    "symbol": st.symbol if st else "?",
                    "name": st.name if st else "?",
                    "score": round(sc.total_score, 1),
                })

    # risk samples
    risk_sigs = (
        db.query(TradeSignal, Stock)
        .join(Stock, TradeSignal.stock_id == Stock.id)
        .filter(TradeSignal.signal_source == REAL_SIGNAL_SOURCE,
                TradeSignal.signal_type.in_(["REDUCE", "SELL"]))
        .order_by(TradeSignal.signal_date.desc())
        .limit(6)
        .all()
    )
    risk_samples = []
    # 信号批次日期 = 最新行情交易日（可解释来源）
    latest_trade_date = db.query(func.max(DailyPrice.trade_date)).scalar()
    batch_date_str = str(latest_trade_date) if latest_trade_date else None
    for sig, st in risk_sigs:
        sc = db.query(StockScore).filter(StockScore.stock_id == st.id, StockScore.score_source == REAL_SCORE_SOURCE).first()
        ind_fields = _stock_industry_fields(st)
        expl = build_observation_explanation(sc, sig, _signal_label(sig.signal_type))
        missing = list(ind_fields["missingFields"])
        missing.extend(expl["missingFields"])
        # 信号更新时间优先 TradeSignal.signal_date，其次批次日期
        sig_updated = str(sig.signal_date) if sig.signal_date else batch_date_str
        if sig_updated is None:
            missing.append("updatedAt")
        # source 真实性：有真实信号即 real_calculated；score=null 不影响信号真实性
        # 但 score=null 时 missingFields 必须含 score，且 scope 标记风险观察
        has_real_score = sc is not None and sc.total_score is not None
        if not has_real_score:
            missing.append("score")
        risk_samples.append({
            "symbol": st.symbol,
            "name": st.name,
            "score": round(sc.total_score, 1) if sc and sc.total_score is not None else None,
            "signal_label": _signal_label(sig.signal_type),
            "industry": ind_fields["industry"],
            "sector": ind_fields["sector"],
            "concepts": ind_fields["concepts"],
            "observationReason": expl["observationReason"],
            "riskReminder": expl["riskReminder"],
            "reasonSource": expl["reasonSource"],
            "sourceStatus": _build_source_status(
                "real_calculated",  # 有真实 TradeSignal（real_calculated 来源），信号本身真实
                provider="database",
                scope="risk_observation",  # 本轮收口：风险观察样本用专用 scope
                updated_at=sig_updated,
                message="基于已接入真实信号与风险观察样本生成；更新时间为当前信号批次日期" if sig_updated else "基于已接入真实信号与风险观察样本生成；更新时间暂不可用",
                missing_fields=missing,
            ),
        })

    return {
        "core_ready_count": len(core_ready),
        "risk_observation_count": risk_count,
        # 语义修正：data_quality_limited = 已有 real 评分但未达 core_ready 标准（价格<60 或无财务/技术指标）
        # 不再用 max(0, real_count - core_ready - risk) 混减（三个不同维度相减无意义）
        "data_quality_limited_count": max(0, real_count - len(core_ready)),
        "total_analyzed_count": real_count,
        "demo_count": demo_count,
        "core_ready_samples": core_ready,
        "risk_observation_samples": risk_samples,
    }


def _signal_label(sig_type: str) -> str:
    return {"BUY": "高关注", "ADD": "增强关注", "WATCH": "观察", "REDUCE": "风险升高", "SELL": "回避观察", "DATA_INSUFFICIENT": "数据质量受限"}.get(sig_type, sig_type)


def build_cockpit_data(db: Session, include_demo: bool = False) -> dict[str, Any]:
    """构建投研驾驶舱完整数据"""
    from app.services.data_credibility import REAL_SCORE_SOURCE, DEMO_SCORE_SOURCE, REAL_SIGNAL_SOURCE

    now = datetime.now()
    latest_trade_date = db.query(func.max(DailyPrice.trade_date)).scalar() or date.today()
    report_generated_at = now.isoformat(timespec="seconds")

    # summary
    real_sc = db.query(StockScore).filter(StockScore.score_source == REAL_SCORE_SOURCE).count()
    demo_sc = db.query(StockScore).filter(StockScore.score_source == DEMO_SCORE_SOURCE).count()
    real_sg = db.query(TradeSignal).filter(TradeSignal.signal_source == REAL_SIGNAL_SOURCE).count()
    formal_sg = db.query(TradeSignal).filter(
        TradeSignal.signal_source == REAL_SIGNAL_SOURCE,
        TradeSignal.signal_type.in_(["BUY", "ADD", "WATCH"]),
    ).count()
    risk_sg = db.query(TradeSignal).filter(
        TradeSignal.signal_source == REAL_SIGNAL_SOURCE,
        TradeSignal.signal_type.in_(["REDUCE", "SELL", "DATA_INSUFFICIENT"]),
    ).count()
    priced = db.query(DailyPrice.stock_id).distinct().count()
    industries = db.query(Stock.industry).filter(Stock.industry.isnot(None), Stock.industry != "").distinct().count()

    summary = {
        "real_score_count": real_sc,
        "demo_score_count": demo_sc,
        "formal_signal_count": formal_sg,
        "risk_observation_count": risk_sg,
        "data_quality_limited_count": 0,
        "core_ready_count": 0,
        "backtest_sample_count": db.query(Stock).filter(Stock.market == "A_SHARE", Stock.status == "ACTIVE").count(),
        "price_symbol_count": priced,
        "industry_covered_count": industries,
    }

    # modules
    sector_sentiment = compute_sector_sentiment(db)
    short_rankings = compute_short_rankings(db)
    priority_focus = compute_priority_focus(db)
    sample_obs = compute_sample_observation(db)
    summary["core_ready_count"] = sample_obs["core_ready_count"]

    result = {
        "meta": {
            "generated_at": report_generated_at,
            "signal_date": str(latest_trade_date),
            "data_mode": "real_small_sample",
            "data_mode_label": "真实小样本",
            "source_label": "本地数据库 + 缓存快照",
            "warning": "当前为研究辅助系统，不构成投资建议。",
            "latest_trade_date": str(latest_trade_date),
            "report_generated_at": report_generated_at,
            "date_basis": "latest_daily_price_trade_date",
            "include_demo": include_demo,
        },
        "summary": summary,
        "sectorSentiment": sector_sentiment,
        "shortRankings": short_rankings,
        "priorityFocus": priority_focus,
        "sampleObservation": sample_obs,
        "researchMeta": {
            "research_date": str(latest_trade_date),
            "data_updated_at": report_generated_at,
            "description": "本页面基于本地数据库、真实评分样本与缓存数据生成，仅用于研究辅助。行业情绪、短线排行均来自本地历史价格计算，非实时行情。",
        },
    }

    # 仅在 include_demo=true 时返回 demo_entry，并添加数据边界标注
    if include_demo:
        result["demo_entry"] = {
            "enabled": True,
            "active": True,
            "url": "/dashboard?include_demo=true",
            "label": "查看演示数据",
            "demoDataMode": "notice_only",
            "isDemo": True,
            "dataBoundary": "demo",
            "sourceLabel": "演示数据",
            "demoDisclaimer": "该数据仅用于演示，不参与正式研究结论",
        }
        # 为 summary 中的 demo 计数添加标注
        result["summary"]["demo_data_label"] = "演示数据"
        result["summary"]["demo_disclaimer"] = "该数据仅用于演示，不参与正式研究结论"

    return result
