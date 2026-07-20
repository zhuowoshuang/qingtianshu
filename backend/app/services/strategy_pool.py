"""
策略股票池聚合服务（真实接口驱动，禁止预设股票）。

设计原则：
1. 四方案（高盈利龙头观察 / 低估值高分红核心资产 / 券商弹性增强 / 政策预期低位修复）
   仅作为分组结构，items 必须由后端基于真实数据库字段筛选。
2. 没有真实数据 → items=[]，scheme.status="NOT_READY"，绝不填充样例股票。
3. poolLogic / riskReminder 来自后端真实字段（StockScore.reason_summary / TradeSignal），
   不前端硬编码，不按 symbol 硬编码，不调用 AI 随机生成。
4. sourceStatus.source 表示数据来源类型，scope 表示数据范围；
   candidate_pool 永远放 scope，绝不放 source。
5. missingFields 真实反映缺失字段（concepts 始终缺失——DB 无概念列）。
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import and_, case, func
from sqlalchemy.orm import Session

from app.models.daily_price import DailyPrice
from app.models.financial_metric import FinancialMetric
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.trade_signal import TradeSignal
from app.services.compliance import sanitize_research_text


# ── concepts 本地映射（local_mapping，非实时数据源）──
_CONCEPT_MAP: dict[str, dict] = {}
_concept_file = Path(__file__).resolve().parent / "data_provider" / "concept_mapping.json"
if _concept_file.exists():
    try:
        _CONCEPT_MAP = json.loads(_concept_file.read_text(encoding="utf-8"))
    except Exception:  # pragma: no cover - defensive
        _CONCEPT_MAP = {}

# ── industry 规范化有限映射（service 层规范化，不写库）──
INDUSTRY_NORMALIZE_MAP = {
    "证券": "证券",
    "证券业": "证券",
    "券商": "证券",
    "券商信托": "证券",
    "银行": "银行",
    "白酒": "白酒/消费",
    "饮料制造": "白酒/消费",
    "房地产": "房地产",
    "房地产开发": "房地产",
}


# ── 四方案框架定义（仅名称与描述，不含任何股票）──
SCHEME_DEFINITIONS = [
    {
        "schemeId": "profit_leader_watch",
        "schemeName": "高盈利龙头观察",
        "schemeDescription": "按真实财务盈利能力（ROE / 净利率）与质量分筛选的龙头观察样本，需有估值字段辅助。",
        "requiredFields": ["quality_score", "roe", "valuation"],
    },
    {
        "schemeId": "dividend_core_asset",
        "schemeName": "低估值高分红核心资产",
        "schemeDescription": "按真实估值（PE/PB）与股息率筛选的低估值高分红研究样本，需有估值分辅助。",
        "requiredFields": ["valuation_score", "pe", "pb", "dividend_yield"],
    },
    {
        "schemeId": "broker_elasticity",
        "schemeName": "券商弹性增强",
        "schemeDescription": "按行业字段识别证券方向、结合趋势分与成交活跃度的弹性观察样本。",
        "requiredFields": ["industry", "trend_score", "turnover"],
    },
    {
        "schemeId": "policy_low_repair",
        "schemeName": "政策预期低位修复",
        "schemeDescription": "按行业字段识别地产/政策相关方向、结合估值低位与风险/趋势字段的低位修复观察样本。",
        "requiredFields": ["industry", "valuation", "trend"],
    },
]

# 证券行业识别关键词（用于 industry 字段文本匹配，不按股票名称硬判断）
BROKER_INDUSTRY_KEYWORDS = ("证券",)
# 地产 / 政策相关方向识别关键词
POLICY_INDUSTRY_KEYWORDS = ("房地产", "地产", "建筑", "建材", "基建", "银行")


def _build_source_status(
    source: str,
    *,
    provider: str = "database",
    scope: str = "strategy_pool",
    updated_at: str | None = None,
    message: str = "",
    missing_fields: list[str] | None = None,
) -> dict[str, Any]:
    """构造统一 sourceStatus 对象。

    口径（与 dashboard_cockpit 一致）：
    - source = 数据来源类型（real_calculated / database / cache / unavailable）
    - scope  = 数据范围（strategy_pool / candidate_pool / single_stock / unavailable）
    - candidate_pool 永远放 scope，绝不放 source
    """
    return {
        "source": source,
        "provider": provider,
        "scope": scope,
        "updatedAt": updated_at,
        "message": message,
        "missingFields": missing_fields or [],
    }


def normalize_industry(industry: str | None) -> str | None:
    """规范化行业字段（有限映射，不写库，不强行猜）。"""
    if not industry or not industry.strip():
        return None
    ind = industry.strip()
    if ind in INDUSTRY_NORMALIZE_MAP:
        return INDUSTRY_NORMALIZE_MAP[ind]
    for key, val in INDUSTRY_NORMALIZE_MAP.items():
        if key in ind:
            return val
    return ind  # 无映射则原样返回


def _concept_fields(symbol: str) -> tuple[list[str], str, list[str]]:
    """从本地 concept_mapping.json 读取概念。返回 (concepts, conceptSource, missing)。

    本地映射非实时数据源，conceptSource=local_mapping。
    无映射 → concepts=[], missing 含 concepts。
    """
    entry = _CONCEPT_MAP.get(symbol, {})
    concepts = entry.get("concepts", []) if entry else []
    if concepts:
        return list(concepts), "local_mapping", []
    return [], "unavailable", ["concepts"]


def _industry_fields(stock: Stock) -> dict[str, Any]:
    """从 Stock 表取真实 industry / sector；concepts 从本地映射读取。

    禁止编造行业 / 概念。无数据时返回 null / []，由 missingFields 标记。
    industryNormalized 由有限映射生成，无映射则原样返回。
    """
    missing: list[str] = []
    industry = stock.industry if (stock.industry and stock.industry.strip()) else None
    sector = stock.sector if (stock.sector and stock.sector.strip()) else None
    industry_normalized = normalize_industry(industry)
    # concepts 从本地映射读取
    concepts, concept_source, concept_missing = _concept_fields(stock.symbol)
    missing.extend(concept_missing)
    if industry is None:
        missing.append("industry")
    if sector is None:
        missing.append("sector")
    if industry_normalized is None and industry is not None:
        # 有原始 industry 但无规范化映射 → 不算缺失，原样返回
        pass
    return {
        "industry": industry,
        "industryNormalized": industry_normalized,
        "sector": sector,
        "concepts": concepts,
        "conceptSource": concept_source,
        "missingFields": missing,
    }


def _build_pool_logic_and_risk(
    score: StockScore | None,
    signal: TradeSignal | None,
    scheme_id: str,
    hit_conditions: list[str] | None = None,
) -> tuple[str | None, str | None, str, list[str]]:
    """生成 poolLogic / riskReminder，4 级优先级（与 cockpit build_observation_explanation 对齐）。

    返回 (pool_logic, risk_reminder, reason_source, missing)。
    不调用外部模型，不按 symbol 硬编码，不编造风险，不生成投资建议。
    所有文本经 sanitize_research_text 处理（合规词替换 + 乱码兜底）。
    结构化生成（优先级 3）基于 scheme 条件命中项，不编造具体结论。
    """
    missing: list[str] = []
    pool_logic: str | None = None
    risk_reminder: str | None = None
    reason_source = "fallback_empty"

    # 优先级 1：reason_summary 含 | → 拆分优势 / 风险
    if score and score.reason_summary:
        raw = score.reason_summary.strip()
        sanitized = sanitize_research_text(raw)
        # 乱码兜底：sanitize 后若仍含乱码标记，返回隐藏文案
        if "编码异常" in sanitized or not sanitized:
            pool_logic = None
            risk_reminder = None
            reason_source = "data_incomplete"
            missing.append("poolLogic")
            missing.append("riskReminder")
            missing.append("reason_summary_encoding")
        elif "|" in sanitized:
            parts = sanitized.split("|", 1)
            pool_logic = parts[0].strip()[:200] or None
            risk_reminder = parts[1].strip()[:200] or None
            reason_source = "stock_score_reason_summary"
        else:
            # 优先级 2：单段 reason_summary → pool_logic=全文，risk_reminder 按规则保守生成
            pool_logic = sanitized[:200] or None
            risk_reminder = _conservative_risk(score, signal)
            reason_source = "derived_from_reason_summary"
    elif score and score.total_score is not None:
        # 优先级 3：无 reason_summary 但有 score → 结构化生成（基于 scheme 条件命中项）
        score_val = round(score.total_score, 1)
        cond_text = "、".join(hit_conditions) if hit_conditions else "符合该方案筛选规则"
        pool_logic = sanitize_research_text(
            f"该样本综合观察分为 {score_val}，{cond_text}，进入 {scheme_id} 方案观察范围。"
        ) or None
        risk_reminder = sanitize_research_text(_conservative_risk(score, signal))
        reason_source = "derived_from_score_signal"
    else:
        # 优先级 4：score=null 且无 signal → 数据说明
        pool_logic = None
        risk_reminder = None
        reason_source = "data_incomplete"
        missing.append("poolLogic")
        missing.append("riskReminder")
        missing.append("score")

    # 若 risk_reminder 仍为空但有 pool_logic，补一条保守提醒（不编造具体风险）
    if pool_logic and not risk_reminder:
        risk_reminder = sanitize_research_text(_conservative_risk(score, signal))
    if not pool_logic and "poolLogic" not in missing:
        missing.append("poolLogic")
    if not risk_reminder and "riskReminder" not in missing:
        missing.append("riskReminder")

    return pool_logic, risk_reminder, reason_source, missing


def _conservative_risk(score: StockScore | None, signal: TradeSignal | None) -> str:
    """保守风险提醒（不投顾、不编造具体风险）。"""
    label = (signal.signal_type if signal else None) or (score.rating if score else None)
    if label in ("REDUCE", "SELL"):
        return "当前样本处于风险观察状态，未进入正式正向信号，不代表积极结论。"
    if label in ("WATCH", "DATA_INSUFFICIENT"):
        return "当前样本处于观察状态，数据完整性待验证，结论需结合更多维度确认。"
    if score is not None and score.risk_score is not None and score.risk_score < 5:
        return "当前风险评分偏低，修复节奏可能较慢，需等待更明确的数据与趋势确认。"
    return "当前结论仅反映模型观察状态，不代表正式投资结论，需结合估值、财务与技术指标继续观察。"


def _item_status(score: StockScore | None, signal: TradeSignal | None) -> str:
    """item.status 来自后端真实 rating / signal_type，不前端硬编码。"""
    sig_type = signal.signal_type if signal else None
    rating = score.rating if score else None
    if sig_type in ("REDUCE", "SELL") or rating in ("REDUCE", "SELL"):
        return "风险观察"
    if sig_type in ("WATCH",) or rating in ("WATCH",):
        return "等待确认"
    if score is not None and score.total_score is not None and score.total_score >= 70:
        return "重点跟踪"
    if score is not None and score.risk_score is not None and score.risk_score < 5:
        return "风险观察"
    return "观察"


def _build_item(
    stock: Stock,
    score: StockScore | None,
    price: DailyPrice | None,
    signal: TradeSignal | None,
    scheme_id: str,
    batch_date: str | None,
    hit_conditions: list[str] | None = None,
) -> dict[str, Any]:
    """构造单个策略池 item。所有字段来自真实 DB，无则 null / [] / missingFields。"""
    ind = _industry_fields(stock)
    pool_logic, risk_reminder, reason_source, logic_missing = _build_pool_logic_and_risk(
        score, signal, scheme_id, hit_conditions
    )

    missing: list[str] = list(ind["missingFields"])
    missing.extend(logic_missing)
    # score 缺失
    if score is None or score.total_score is None:
        if "score" not in missing:
            missing.append("score")
    # 估值字段缺失
    if price is not None:
        if price.pe is None and "pe" not in missing:
            missing.append("pe")
        if price.pb is None and "pb" not in missing:
            missing.append("pb")
        if price.dividend_yield is None and "dividend_yield" not in missing:
            missing.append("dividend_yield")
        if price.turnover_rate is None and "turnover_rate" not in missing:
            missing.append("turnover_rate")
    if batch_date is None and "updatedAt" not in missing:
        missing.append("updatedAt")

    # source 真实性：有 real_calculated 评分即 real_calculated；否则 database / unavailable
    if score is not None and score.score_source == "real_calculated":
        src = "real_calculated"
        provider = "model"
    elif score is not None:
        src = "database"
        provider = "database"
    else:
        src = "unavailable"
        provider = "unavailable"

    # industrySource 标注
    if ind["industry"] is not None:
        industry_source = "database"
    else:
        industry_source = "unavailable"

    return {
        "symbol": stock.symbol,
        "name": stock.name,
        "score": round(score.total_score, 1) if (score and score.total_score is not None) else None,
        "rating": score.rating if score else None,
        "poolLogic": pool_logic,
        "riskReminder": risk_reminder,
        "reasonSource": reason_source,
        "industry": ind["industry"],
        "industryNormalized": ind["industryNormalized"],
        "industrySource": industry_source,
        "sector": ind["sector"],
        "concepts": ind["concepts"],
        "conceptSource": ind["conceptSource"],
        "status": _item_status(score, signal),
        "detailUrl": f"/stocks/{stock.symbol}",
        "sourceStatus": _build_source_status(
            src,
            provider=provider,
            scope="strategy_pool",
            updated_at=batch_date,
            message="基于已接入评分与策略池规则生成；更新时间为当前评分批次日期"
            if batch_date
            else "基于已接入评分与策略池规则生成；更新时间暂不可用",
            missing_fields=missing,
        ),
        "missingFields": missing,
    }


def _latest_score_date(db: Session) -> date | None:
    return (
        db.query(func.max(StockScore.score_date))
        .filter(StockScore.score_source == "real_calculated")
        .scalar()
    )


def _latest_price_for(db: Session, stock_id: int) -> DailyPrice | None:
    cached = getattr(db, "_strategy_pool_price_map", None)
    if cached is not None:
        return cached.get(stock_id)
    return (
        db.query(DailyPrice)
        .filter(DailyPrice.stock_id == stock_id)
        .order_by(DailyPrice.trade_date.desc())
        .first()
    )


def _latest_financial_for(db: Session, stock_id: int) -> FinancialMetric | None:
    cached = getattr(db, "_strategy_pool_financial_map", None)
    if cached is not None:
        return cached.get(stock_id)
    return (
        db.query(FinancialMetric)
        .filter(FinancialMetric.stock_id == stock_id)
        .order_by(FinancialMetric.report_date.desc().nullslast())
        .first()
    )


def _latest_signal_for(db: Session, stock_id: int) -> TradeSignal | None:
    cached = getattr(db, "_strategy_pool_signal_map", None)
    if cached is not None:
        return cached.get(stock_id)
    return (
        db.query(TradeSignal)
        .filter(TradeSignal.stock_id == stock_id, TradeSignal.signal_source == "real_calculated")
        .order_by(TradeSignal.signal_date.desc())
        .first()
    )


def _real_scored_stocks(db: Session) -> list[tuple[StockScore, Stock]]:
    """取最新批次的 real_calculated 评分股票（仅真实评分，不混入 demo）。"""
    latest = _latest_score_date(db)
    if not latest:
        return []
    return (
        db.query(StockScore, Stock)
        .join(Stock, StockScore.stock_id == Stock.id)
        .filter(
            StockScore.score_date == latest,
            StockScore.score_source == "real_calculated",
            StockScore.calculation_mode == "full_fundamental",
            Stock.status == "ACTIVE",
        )
        .all()
    )


def _preload_strategy_pool_records(db: Session, stock_ids: list[int]) -> None:
    """Load latest auxiliary records once; scheme builders otherwise become N+1."""
    if not stock_ids:
        db._strategy_pool_price_map = {}
        db._strategy_pool_financial_map = {}
        db._strategy_pool_signal_map = {}
        return

    latest_price_dates = (
        db.query(DailyPrice.stock_id, func.max(DailyPrice.trade_date).label("latest_trade_date"))
        .filter(DailyPrice.stock_id.in_(stock_ids))
        .group_by(DailyPrice.stock_id)
        .subquery()
    )
    prices = (
        db.query(DailyPrice)
        .join(
            latest_price_dates,
            and_(
                DailyPrice.stock_id == latest_price_dates.c.stock_id,
                DailyPrice.trade_date == latest_price_dates.c.latest_trade_date,
            ),
        )
        .all()
    )
    db._strategy_pool_price_map = {stock_id: None for stock_id in stock_ids}
    db._strategy_pool_price_map.update({row.stock_id: row for row in prices})

    financial_rows = (
        db.query(FinancialMetric)
        .filter(FinancialMetric.stock_id.in_(stock_ids))
        .all()
    )
    db._strategy_pool_financial_map = {stock_id: None for stock_id in stock_ids}
    for row in financial_rows:
        current = db._strategy_pool_financial_map.get(row.stock_id)
        current_date = row.report_date or date.min
        previous_date = (current.report_date if current else None) or date.min
        if current is None or current_date > previous_date:
            db._strategy_pool_financial_map[row.stock_id] = row

    signal_rows = (
        db.query(TradeSignal)
        .filter(
            TradeSignal.stock_id.in_(stock_ids),
            TradeSignal.signal_source == "real_calculated",
        )
        .all()
    )
    db._strategy_pool_signal_map = {stock_id: None for stock_id in stock_ids}
    for row in signal_rows:
        current = db._strategy_pool_signal_map.get(row.stock_id)
        if current is None or row.signal_date > current.signal_date:
            db._strategy_pool_signal_map[row.stock_id] = row


def _scheme_profit_leader(
    db: Session,
    scored: list[tuple[StockScore, Stock]],
    batch_date: str | None,
    limit: int = 20,
) -> tuple[list[dict], list[str], list[str]]:
    """方案1：高盈利龙头观察。

    保守规则（仅在真实字段存在时使用）：
    - quality_score >= 15（盈利质量）
    - FinancialMetric.roe 不为 None 且 >= 12（真实 ROE）
    - DailyPrice.pe 不为 None（有估值字段辅助）
    字段不足 → items=[]，返回 missingFields 与 notReadyReason。
    """
    items: list[dict] = []
    missing_scheme: list[str] = []
    not_ready_reasons: list[str] = []
    has_quality = has_roe = has_valuation = False
    for score, stock in scored:
        if (score.quality_score or 0) >= 15:
            has_quality = True
        fin = _latest_financial_for(db, stock.id)
        price = _latest_price_for(db, stock.id)
        if fin and fin.roe is not None and fin.roe >= 12:
            has_roe = True
        if price and price.pe is not None:
            has_valuation = True
        if (score.quality_score or 0) < 15:
            continue
        if fin is None or fin.roe is None or fin.roe < 12:
            continue
        if price is None or price.pe is None:
            continue
        signal = _latest_signal_for(db, stock.id)
        hits = [f"质量分 {score.quality_score:.0f}>=15", f"ROE {fin.roe:.1f}>=12", "PE 已接入"]
        items.append(_build_item(stock, score, price, signal, "profit_leader_watch", batch_date, hits))
        if len(items) >= limit:
            break
    if not items:
        missing_scheme = ["quality_score", "roe", "valuation"]
        if not has_quality:
            not_ready_reasons.append("score_filter_not_met")
        if not has_roe:
            not_ready_reasons.append("roe_missing")
        if not has_valuation:
            not_ready_reasons.append("valuation_missing")
        if not not_ready_reasons:
            not_ready_reasons.append("no_sample_meet_all_conditions")
    return items, missing_scheme, not_ready_reasons


def _scheme_dividend_core(
    db: Session,
    scored: list[tuple[StockScore, Stock]],
    batch_date: str | None,
    limit: int = 20,
) -> tuple[list[dict], list[str], list[str]]:
    """方案2：低估值高分红核心资产。

    保守规则：
    - valuation_score >= 8（估值分）
    - DailyPrice.pe 不为 None 且 0 < pe <= 25（低估值）
    - DailyPrice.dividend_yield 不为 None 且 > 0（有分红字段）
    字段不足 → items=[]，返回 missingFields 与 notReadyReason。
    """
    items: list[dict] = []
    missing_scheme: list[str] = []
    not_ready_reasons: list[str] = []
    has_val_score = has_low_pe = has_div = False
    for score, stock in scored:
        if (score.valuation_score or 0) >= 8:
            has_val_score = True
        price = _latest_price_for(db, stock.id)
        if price and price.pe is not None and 0 < price.pe <= 25:
            has_low_pe = True
        if price and price.dividend_yield is not None and price.dividend_yield > 0:
            has_div = True
        if (score.valuation_score or 0) < 8:
            continue
        if price is None or price.pe is None or not (0 < price.pe <= 25):
            continue
        if price.dividend_yield is None or price.dividend_yield <= 0:
            continue
        signal = _latest_signal_for(db, stock.id)
        hits = [f"估值分 {score.valuation_score:.0f}>=8", f"PE {price.pe:.1f}<=25", f"股息率 {price.dividend_yield:.2f}%"]
        items.append(_build_item(stock, score, price, signal, "dividend_core_asset", batch_date, hits))
        if len(items) >= limit:
            break
    if not items:
        missing_scheme = ["dividendYield", "valuation", "assetQuality"]
        if not has_val_score:
            not_ready_reasons.append("score_filter_not_met")
        if not has_low_pe:
            not_ready_reasons.append("valuation_missing")
        if not has_div:
            # 区分：DB 全库无 dividend_yield>0 vs 有但样本未达标
            if not getattr(db, "_strategy_pool_has_dividend_history", False):
                not_ready_reasons.append("dividend_yield_no_history")
            else:
                not_ready_reasons.append("dividend_yield_missing_or_not_matched")
        if not not_ready_reasons:
            not_ready_reasons.append("no_sample_meet_all_conditions")
    return items, missing_scheme, not_ready_reasons


def _scheme_broker_elasticity(
    db: Session,
    scored: list[tuple[StockScore, Stock]],
    batch_date: str | None,
    limit: int = 20,
) -> tuple[list[dict], list[str], list[str]]:
    """方案3：券商弹性增强。

    保守规则：
    - industryNormalized 含「证券」（按规范化行业字段，不按股票名称）
    - trend_score >= 8（趋势分）
    - DailyPrice.turnover_rate 不为 None（有成交活跃度字段）
    字段不足 → items=[]，返回 missingFields 与 notReadyReason。
    """
    items: list[dict] = []
    missing_scheme: list[str] = []
    not_ready_reasons: list[str] = []
    has_securities_industry = has_trend = has_turnover = False
    for score, stock in scored:
        ind_norm = normalize_industry(stock.industry)
        if ind_norm == "证券":
            has_securities_industry = True
        if (score.trend_score or 0) >= 8:
            has_trend = True
        price = _latest_price_for(db, stock.id)
        # 0 值 turnover_rate 等同缺失（不认为"有成交活跃度字段"）
        if price and price.turnover_rate is not None and price.turnover_rate > 0:
            has_turnover = True
        if ind_norm != "证券":
            continue
        if (score.trend_score or 0) < 8:
            continue
        if price is None or price.turnover_rate is None or price.turnover_rate <= 0:
            continue
        signal = _latest_signal_for(db, stock.id)
        hits = [f"行业=证券（原始 {stock.industry or '空'}）", f"趋势分 {score.trend_score:.0f}>=8", f"换手率 {price.turnover_rate:.2f}%"]
        items.append(_build_item(stock, score, price, signal, "broker_elasticity", batch_date, hits))
        if len(items) >= limit:
            break
    if not items:
        missing_scheme = ["industry", "turnover", "marketBeta"]
        if not has_securities_industry:
            not_ready_reasons.append("no_securities_industry")
        if not has_trend:
            not_ready_reasons.append("score_filter_not_met")
        if not has_turnover:
            # 区分：DB 全库无 turnover_rate>0 vs 有但最新交易日缺失
            if not getattr(db, "_strategy_pool_has_turnover_history", False):
                not_ready_reasons.append("turnover_rate_no_history")
            else:
                not_ready_reasons.append("turnover_rate_missing_or_not_matched")
        if not not_ready_reasons:
            not_ready_reasons.append("no_sample_meet_all_conditions")
    return items, missing_scheme, not_ready_reasons


def _scheme_policy_low_repair(
    db: Session,
    scored: list[tuple[StockScore, Stock]],
    batch_date: str | None,
    limit: int = 20,
) -> tuple[list[dict], list[str], list[str]]:
    """方案4：政策预期低位修复。

    保守规则：
    - industryNormalized 含地产/政策相关关键词（按规范化行业字段）
    - DailyPrice.pe 不为 None 且 pe <= 20（估值低位）
    - trend_score >= 6 或 risk_score >= 5（趋势/风险字段，二者满足其一）
    字段不足 → items=[]，返回 missingFields 与 notReadyReason。
    """
    items: list[dict] = []
    missing_scheme: list[str] = []
    not_ready_reasons: list[str] = []
    has_policy_industry = has_low_pe = has_trend_or_risk = False
    for score, stock in scored:
        ind_norm = normalize_industry(stock.industry)
        if ind_norm in POLICY_INDUSTRY_KEYWORDS or (stock.industry and any(k in stock.industry for k in POLICY_INDUSTRY_KEYWORDS)):
            has_policy_industry = True
        price = _latest_price_for(db, stock.id)
        if price and price.pe is not None and price.pe <= 20:
            has_low_pe = True
        if (score.trend_score or 0) >= 6 or (score.risk_score or 0) >= 5:
            has_trend_or_risk = True
        if not (stock.industry and any(k in stock.industry for k in POLICY_INDUSTRY_KEYWORDS)):
            continue
        if price is None or price.pe is None or price.pe > 20:
            continue
        if (score.trend_score or 0) < 6 and (score.risk_score or 0) < 5:
            continue
        signal = _latest_signal_for(db, stock.id)
        cond = f"趋势分 {score.trend_score:.0f}>=6" if (score.trend_score or 0) >= 6 else f"风险分 {score.risk_score:.0f}>=5"
        hits = [f"行业={stock.industry}", f"PE {price.pe:.1f}<=20", cond]
        items.append(_build_item(stock, score, price, signal, "policy_low_repair", batch_date, hits))
        if len(items) >= limit:
            break
    if not items:
        missing_scheme = ["industry", "valuation", "trend"]
        if not has_policy_industry:
            not_ready_reasons.append("no_policy_industry")
        if not has_low_pe:
            not_ready_reasons.append("valuation_missing")
        if not has_trend_or_risk:
            not_ready_reasons.append("score_filter_not_met")
        if not not_ready_reasons:
            not_ready_reasons.append("no_sample_meet_all_conditions")
    return items, missing_scheme, not_ready_reasons


def _risk_items(db: Session, batch_date: str | None, limit: int = 20) -> list[dict]:
    """风险观察池：来自真实 REDUCE/SELL 信号（不预设股票）。"""
    risk_sigs = (
        db.query(TradeSignal, Stock)
        .join(Stock, TradeSignal.stock_id == Stock.id)
        .filter(
            TradeSignal.signal_source == "real_calculated",
            TradeSignal.calculation_mode == "full_fundamental",
            TradeSignal.signal_type.in_(["REDUCE", "SELL"]),
            Stock.status == "ACTIVE",
        )
        .order_by(TradeSignal.signal_date.desc())
        .limit(limit)
        .all()
    )
    items: list[dict] = []
    for sig, stock in risk_sigs:
        score = (
            db.query(StockScore)
            .filter(
                StockScore.stock_id == stock.id,
                StockScore.score_source == "real_calculated",
                StockScore.calculation_mode == "full_fundamental",
            )
            .order_by(StockScore.score_date.desc())
            .first()
        )
        price = _latest_price_for(db, stock.id)
        item = _build_item(stock, score, price, sig, "risk_observation", batch_date)
        # 风险池 scope 用 risk_observation
        item["sourceStatus"]["scope"] = "risk_observation"
        items.append(item)
    return items


def build_strategy_pools(db: Session, scheme_limit: int = 20) -> dict[str, Any]:
    """构建策略股票池完整数据。

    返回结构契约见 docs/strategy-pool-contract.md。
    无真实数据 → items=[]，绝不填充样例股票。
    """
    latest_date = _latest_score_date(db)
    batch_date_str = str(latest_date) if latest_date else None

    # meta.batchDate 与 updatedAt 对齐到评分日（batch_date_str），避免行情日与评分日差 1 天造成批次错位
    # 历史问题：meta.batchDate 用行情日（07-07），updatedAt 用评分日（07-08），前端展示批次不一致
    meta_batch_date = batch_date_str

    scored = _real_scored_stocks(db)
    scored_stock_ids = {stock.id for _, stock in scored}
    # Risk signals are sourced independently from the scored page. Include
    # their stocks in the batch preload so the performance cache cannot hide
    # risk-item price or signal data.
    risk_stock_ids = {
        stock_id
        for (stock_id,) in db.query(TradeSignal.stock_id)
        .filter(
            TradeSignal.signal_source == "real_calculated",
            TradeSignal.calculation_mode == "full_fundamental",
            TradeSignal.signal_type.in_(["REDUCE", "SELL"]),
        )
        .distinct()
        .all()
    }
    _preload_strategy_pool_records(db, list(scored_stock_ids | risk_stock_ids))
    availability = db.query(
        func.max(case((DailyPrice.dividend_yield > 0, 1), else_=0)).label("has_dividend"),
        func.max(case((DailyPrice.turnover_rate > 0, 1), else_=0)).label("has_turnover"),
    ).one()
    db._strategy_pool_has_dividend_history = bool(availability.has_dividend)
    db._strategy_pool_has_turnover_history = bool(availability.has_turnover)

    # 全部真实评分样本数
    real_score_count = len(scored)

    # 无任何真实评分 → 全部方案 NOT_READY，meta.dataMode=unavailable
    if not scored:
        schemes = []
        for defn in SCHEME_DEFINITIONS:
            schemes.append({
                "schemeId": defn["schemeId"],
                "schemeName": defn["schemeName"],
                "schemeDescription": defn["schemeDescription"],
                "status": "NOT_READY",
                "notReadyReason": ["no_real_score"],
                "sourceStatus": _build_source_status(
                    "unavailable",
                    provider="unavailable",
                    scope="strategy_pool",
                    updated_at=None,
                    message="真实评分样本尚未接入，该方案暂不具备真实筛选条件。",
                    missing_fields=list(defn["requiredFields"]),
                ),
                "items": [],
                "missingFields": list(defn["requiredFields"]),
            })
        return {
            "meta": {
                "dataMode": "unavailable",
                "batchDate": meta_batch_date,
                "updatedAt": batch_date_str,
                "message": "真实评分样本尚未接入，所有方案暂不具备真实筛选条件，不展示任何预设股票。",
            },
            "schemes": schemes,
            "allItems": [],
            "riskItems": [],
            "sourceStatus": _build_source_status(
                "unavailable",
                provider="unavailable",
                scope="strategy_pool",
                updated_at=batch_date_str,
                message="真实评分样本尚未接入。",
                missing_fields=["real_score"],
            ),
        }

    # 四方案分别筛选
    builders = {
        "profit_leader_watch": _scheme_profit_leader,
        "dividend_core_asset": _scheme_dividend_core,
        "broker_elasticity": _scheme_broker_elasticity,
        "policy_low_repair": _scheme_policy_low_repair,
    }

    schemes = []
    all_items: list[dict] = []
    any_ready = False
    any_partial = False

    for defn in SCHEME_DEFINITIONS:
        items, scheme_missing, not_ready_reasons = builders[defn["schemeId"]](db, scored, batch_date_str, limit=scheme_limit)
        if items:
            status = "READY"
            any_ready = True
            src = "real_calculated"
            provider = "model"
            msg = "基于已接入真实评分与该方案筛选规则生成。"
            missing_for_status: list[str] = []
            not_ready: list[str] = []
        else:
            status = "NOT_READY"
            any_partial = True
            src = "database"
            provider = "database"
            msg = "该方案暂无真实入池标的，当前真实字段不满足筛选条件。"
            missing_for_status = list(scheme_missing)
            not_ready = list(not_ready_reasons)

        scheme_obj = {
            "schemeId": defn["schemeId"],
            "schemeName": defn["schemeName"],
            "schemeDescription": defn["schemeDescription"],
            "status": status,
            "notReadyReason": not_ready,
            "sourceStatus": _build_source_status(
                src,
                provider=provider,
                scope="strategy_pool",
                updated_at=batch_date_str,
                message=msg,
                missing_fields=missing_for_status,
            ),
            "items": items,
            "missingFields": missing_for_status,
        }
        schemes.append(scheme_obj)
        for it in items:
            # 标记所属方案，供全部列表展示
            it_with_scheme = dict(it)
            it_with_scheme["schemeId"] = defn["schemeId"]
            it_with_scheme["schemeName"] = defn["schemeName"]
            all_items.append(it_with_scheme)

    risk_items = _risk_items(db, batch_date_str, limit=scheme_limit)

    # meta.dataMode
    if any_ready and not any_partial:
        data_mode = "real_calculated"
        meta_msg = "策略股票池基于真实评分与方案筛选规则生成，仅供研究观察，不构成投资建议。"
    elif any_ready and any_partial:
        data_mode = "partial"
        meta_msg = "部分方案已具备真实入池标的，部分方案暂不具备筛选条件，未展示预设股票。"
    else:
        data_mode = "partial"
        meta_msg = "真实评分样本已接入，但当前样本均不满足四方案筛选条件，未展示任何预设股票。"

    return {
        "meta": {
            "dataMode": data_mode,
            "batchDate": meta_batch_date,
            "updatedAt": batch_date_str,
            "message": meta_msg,
            "realScoreCount": real_score_count,
        },
        "schemes": schemes,
        "allItems": all_items,
        "riskItems": risk_items,
        "sourceStatus": _build_source_status(
            "real_calculated" if any_ready else "database",
            provider="model" if any_ready else "database",
            scope="strategy_pool",
            updated_at=batch_date_str,
            message=meta_msg,
            missing_fields=[] if any_ready else ["strategy_pool_ready"],
        ),
    }
