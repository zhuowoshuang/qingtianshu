"""Deterministic facts and summaries for the memory-review workbench."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.models.ai_memory import MemoryEntry, ReflectionSession
from app.models.data_contract import TradingCalendarSession
from app.models.daily_price import DailyPrice
from app.models.stock import Stock


METHOD_VERSION = "memory_review_facts_v1"


def latest_completed_trade_date(db: Session) -> date | None:
    """Use only completed dates strictly before the current natural date."""
    return db.query(func.max(DailyPrice.trade_date)).filter(DailyPrice.trade_date < date.today()).scalar()


def market_data_state(db: Session) -> dict[str, Any]:
    as_of = latest_completed_trade_date(db)
    expected = db.query(func.max(TradingCalendarSession.session_date)).filter(TradingCalendarSession.market == "A_SHARE", TradingCalendarSession.is_open.is_(True), TradingCalendarSession.session_date < date.today()).scalar()
    stale = as_of is None or (expected is not None and as_of < expected) or (expected is None and as_of < date.today() - timedelta(days=3))
    return {
        "data_as_of": as_of.isoformat() if as_of else None,
        "data_status": "unavailable" if as_of is None else ("stale" if stale else "ready"),
        "expected_completed_trade_date": expected.isoformat() if expected else None,
        "message": "暂无可用的完整交易日日线。" if as_of is None else ("数据更新滞后，当前使用最近一次可用快照。" if stale else "当前使用最近一个完整交易日快照。"),
        "method_version": METHOD_VERSION,
    }


def stock_fact_snapshot(db: Session, symbol: str | None) -> dict[str, Any]:
    state = market_data_state(db)
    snapshot: dict[str, Any] = {**state, "symbol": symbol, "available": False, "price_change_5d": None, "latest_close": None}
    if not symbol or not state["data_as_of"]:
        return snapshot
    stock = db.query(Stock).filter(Stock.symbol == symbol, Stock.market == "A_SHARE").first()
    if not stock:
        snapshot["message"] = "未找到该A股证券的标准化代码映射。"
        return snapshot
    rows = (
        db.query(DailyPrice)
        .filter(DailyPrice.stock_id == stock.id, DailyPrice.trade_date <= date.fromisoformat(state["data_as_of"]))
        .order_by(desc(DailyPrice.trade_date), desc(DailyPrice.id))
        .limit(6)
        .all()
    )
    if not rows or rows[0].close is None:
        snapshot["message"] = "该股票在截止日缺少有效收盘价。"
        return snapshot
    change = None
    if len(rows) >= 6 and rows[5].close not in (None, 0):
        change = rows[0].close / rows[5].close - 1
    snapshot.update({
        "available": True,
        "stock_name": stock.name,
        "industry": stock.industry,
        "latest_close": rows[0].close,
        "latest_trade_date": rows[0].trade_date.isoformat(),
        "price_change_5d": change,
        "turnover": rows[0].turnover,
        "turnover_rate": rows[0].turnover_rate,
        "source_price_ids": [row.id for row in rows],
    })
    return snapshot


def weekly_facts(db: Session, user_id: int, period_start: date, period_end: date) -> tuple[dict[str, Any], list[int], list[int]]:
    memories = (
        db.query(MemoryEntry)
        .filter(
            MemoryEntry.user_id == user_id,
            MemoryEntry.deleted_at.is_(None),
            MemoryEntry.status == "confirmed",
            func.coalesce(MemoryEntry.occurred_on, func.date(MemoryEntry.created_at)) >= period_start,
            func.coalesce(MemoryEntry.occurred_on, func.date(MemoryEntry.created_at)) <= period_end,
        )
        .order_by(MemoryEntry.created_at)
        .all()
    )
    reflections = (
        db.query(ReflectionSession)
        .filter(
            ReflectionSession.user_id == user_id,
            ReflectionSession.deleted_at.is_(None),
            ReflectionSession.status == "confirmed",
            func.date(ReflectionSession.confirmed_at) >= period_start,
            func.date(ReflectionSession.confirmed_at) <= period_end,
        )
        .order_by(ReflectionSession.confirmed_at)
        .all()
    )
    symbol_counts = Counter((m.symbol, m.stock_name) for m in memories if m.symbol)
    emotion_counts = Counter(m.emotional_state.strip() for m in memories if m.emotional_state and m.emotional_state.strip())
    recurring_emotions = [{"label": label, "count": count} for label, count in emotion_counts.most_common(5) if count >= 2]
    unresolved = [m.validation_question for m in memories if m.validation_question][:5]
    changed = sum(1 for item in reflections if item.judgment_change and item.judgment_change.strip())
    facts = {
        "method_version": "weekly_user_facts_v1",
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "counts": {
            "new_memories": len(memories),
            "completed_reflections": len(reflections),
            "judgment_changes": changed,
            "focus_stocks": len(symbol_counts),
            "unresolved_questions": len(unresolved),
        },
        "focus_stocks": [
            {"symbol": symbol, "stock_name": name, "memory_count": count}
            for (symbol, name), count in symbol_counts.most_common(5)
        ],
        "recurring_emotions": recurring_emotions,
        "unresolved_questions": unresolved,
        "observation_status": "insufficient" if len(memories) < 2 else "facts_ready",
        "observation": None,
        "notice": "本周记录较少，暂不总结重复模式。" if len(memories) < 2 else "这里只汇总用户已确认记录中的事实计数；任何模式仍需用户确认。",
    }
    return facts, [m.id for m in memories], [r.id for r in reflections]
