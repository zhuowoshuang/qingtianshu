"""研究清单 API — 管理系统候选、用户手工添加、风险变化和待复盘对象."""
from __future__ import annotations

from datetime import date, datetime
import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import get_member_user
from app.db.session import get_db
from app.models.research_item import ResearchItem, ResearchItemEvent, ResearchItemSourceEvent
from app.models.candidate import CandidateItem, CandidateBatch, HorizonScenario, RealizedOutcome
from app.models.tracking_record import TrackingRecord
from app.models.stock import Stock

router = APIRouter(prefix="/api/research-list", tags=["研究清单"])

_SOURCE_TYPES = {"system_candidate", "user_added", "risk_change", "historical_candidate"}
_RESEARCH_STATUSES = {"priority_research", "observe", "risk_review", "pending_review", "completed"}
_HORIZONS = {"3", "5", "10"}


@router.get("/runtime")
def research_runtime_diagnostic(user=Depends(get_member_user)):
    """Non-production reconciliation endpoint for PAGE-02C only."""
    app_env = os.getenv("APP_ENV", "production")
    if app_env not in {"isolated_acceptance", "development", "test"}:
        raise HTTPException(status_code=404, detail="not found")
    url = os.getenv("DATABASE_URL", "")
    raw = url.replace("sqlite:///", "")
    return {"app_env": app_env, "database_absolute_path": str(Path(raw).resolve()) if raw else None, "process_id": os.getpid(), "current_user_id": user.id, "current_username": user.username}


def _event(db: Session, item: ResearchItem, event_type: str, description: str, before: str | None = None, after: str | None = None) -> None:
    db.add(ResearchItemEvent(research_item_id=item.id, event_type=event_type, before_status=before, after_status=after, description=description))


def _item_payload(db: Session, item: ResearchItem, user_id: int) -> dict:
    sources = db.query(ResearchItemSourceEvent).filter(ResearchItemSourceEvent.research_item_id == item.id).order_by(ResearchItemSourceEvent.created_at).all()
    candidate = db.query(CandidateItem).filter(CandidateItem.id == item.candidate_item_id).first() if item.candidate_item_id else None
    scenario = db.query(HorizonScenario).filter(
        HorizonScenario.candidate_item_id == item.candidate_item_id,
        HorizonScenario.horizon == "NEXT_OPEN",
        HorizonScenario.return_protocol_version == "v2",
    ).first() if item.candidate_item_id else None
    outcomes = db.query(RealizedOutcome).filter(
        RealizedOutcome.candidate_item_id == item.candidate_item_id,
        RealizedOutcome.return_protocol_version == "v2",
    ).all() if item.candidate_item_id else []
    outcome_map = {o.horizon: o for o in outcomes}
    progress = []
    for horizon, key in (("NEXT_OPEN", "next_open"), ("T+3", "t3"), ("T+5", "t5"), ("T+10", "t10")):
        outcome = outcome_map.get(horizon)
        progress.append({"horizon": key, "status": "not_applicable" if not item.candidate_item_id else ("available" if outcome and outcome.result_status == "available" else "waiting"), "actual_return": outcome.actual_return if outcome else None})
    tracking_query = db.query(TrackingRecord).filter(
        TrackingRecord.user_id == user_id,
        TrackingRecord.lifecycle_status == "active",
    )
    if item.candidate_item_id:
        tracking_query = tracking_query.filter(or_(TrackingRecord.research_item_id == item.id, TrackingRecord.candidate_item_id == item.candidate_item_id))
    else:
        tracking_query = tracking_query.filter(TrackingRecord.research_item_id == item.id)
    tracking = tracking_query.order_by(TrackingRecord.id.desc()).first()
    stock = None if candidate else db.query(Stock).filter(Stock.symbol == item.symbol, Stock.market == "A_SHARE").first()
    sector = candidate.sector if candidate else ((stock.sector or stock.industry) if stock else None)
    return {"id": item.id, "user_id": item.user_id, "symbol": item.symbol, "stock_name": item.stock_name, "sector": sector, "source_type": item.source_type, "source_history": [s.source_type for s in sources], "candidate_batch_id": item.candidate_batch_id, "candidate_item_id": item.candidate_item_id, "added_reason": item.added_reason, "research_status": item.research_status, "planned_horizon": item.planned_horizon, "user_note": item.user_note, "strategy_version": item.strategy_version, "signal_date": str(item.signal_date) if item.signal_date else None, "target_open_date": str(item.target_open_date) if item.target_open_date else None, "scenario_snapshot": None if not scenario else {"sample_size": scenario.sample_size, "p20": scenario.return_p20, "p50": scenario.return_p50, "p80": scenario.return_p80, "positive_ratio": scenario.up_ratio, "sample_start": str(scenario.sample_start) if scenario.sample_start else None, "sample_end": str(scenario.sample_end) if scenario.sample_end else None, "scenario_status": scenario.result_status}, "outcome_progress": progress, "tracking_status": tracking.tracking_type if tracking else "not_tracking", "tracking_record_id": tracking.id if tracking else None, "added_at": str(item.added_at) if item.added_at else None, "updated_at": str(item.updated_at) if item.updated_at else None}


def _a_share_stock(db: Session, symbol: str) -> Stock:
    stock = db.query(Stock).filter(Stock.symbol == symbol, Stock.market == "A_SHARE").first()
    if not stock:
        raise HTTPException(status_code=422, detail="仅支持已标准化的 A 股标的")
    return stock


def _validate_candidate_reference(db: Session, req: "AddResearchItemRequest", stock: Stock) -> None:
    if req.source_type not in _SOURCE_TYPES:
        raise HTTPException(status_code=422, detail="不支持的研究来源")
    if req.planned_horizon is not None and req.planned_horizon not in _HORIZONS:
        raise HTTPException(status_code=422, detail="计划周期仅支持 3、5 或 10 个交易日")
    if req.source_type != "system_candidate":
        if req.candidate_batch_id is not None or req.candidate_item_id is not None:
            raise HTTPException(status_code=422, detail="非系统候选不能绑定候选批次")
        return
    if not req.candidate_batch_id or not req.candidate_item_id:
        raise HTTPException(status_code=422, detail="系统候选必须提供候选批次和候选项")
    candidate = db.query(CandidateItem).filter(
        CandidateItem.id == req.candidate_item_id,
        CandidateItem.batch_id == req.candidate_batch_id,
        CandidateItem.symbol == stock.symbol,
    ).first()
    if not candidate:
        raise HTTPException(status_code=422, detail="候选批次、候选项与股票代码不一致")


class AddResearchItemRequest(BaseModel):
    symbol: str = Field(..., description="股票代码")
    stock_name: str | None = None
    source_type: str = Field(default="user_added", description="来源: system_candidate / user_added / risk_change")
    candidate_batch_id: int | None = None
    candidate_item_id: int | None = None
    added_reason: str | None = None
    planned_horizon: str | None = Field(None, description="计划周期: 3/5/10")
    user_note: str | None = None


class UpdateResearchItemRequest(BaseModel):
    research_status: str | None = Field(None, description="研究状态: priority_research/observe/risk_review/pending_review/completed")
    planned_horizon: str | None = None
    user_note: str | None = None
    added_reason: str | None = None


@router.get("")
def list_research_items(
    source_type: str = Query(None, description="来源过滤: system_candidate / user_added / risk_change"),
    research_status: str = Query(None, description="状态过滤"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    """获取用户研究清单."""
    query = db.query(ResearchItem).filter(ResearchItem.user_id == user.id, ResearchItem.is_active.is_(True))
    if source_type:
        query = query.filter(ResearchItem.source_type == source_type)
    if research_status:
        query = query.filter(ResearchItem.research_status == research_status)

    total = query.count()
    items = (
        query.order_by(ResearchItem.added_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # Counts for stats
    system_count = db.query(ResearchItem).filter(
        ResearchItem.user_id == user.id,
        ResearchItem.source_type == "system_candidate", ResearchItem.is_active.is_(True)
    ).count()
    user_count = db.query(ResearchItem).filter(
        ResearchItem.user_id == user.id,
        ResearchItem.source_type == "user_added", ResearchItem.is_active.is_(True)
    ).count()
    risk_count = db.query(ResearchItem).filter(
        ResearchItem.user_id == user.id,
        ResearchItem.source_type == "risk_change", ResearchItem.is_active.is_(True)
    ).count()
    pending_count = db.query(ResearchItem).filter(
        ResearchItem.user_id == user.id,
        ResearchItem.research_status == "pending_review", ResearchItem.is_active.is_(True)
    ).count()
    completed_count = db.query(ResearchItem).filter(
        ResearchItem.user_id == user.id,
        ResearchItem.research_status == "completed", ResearchItem.is_active.is_(True)
    ).count()
    latest_batch = db.query(CandidateBatch).filter(
        CandidateBatch.data_nature == "real_market"
    ).order_by(CandidateBatch.research_date.desc(), CandidateBatch.id.desc()).first()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size if page_size else 1,
        "research_date": str(latest_batch.research_date) if latest_batch else None,
        "data_as_of": str(latest_batch.data_as_of) if latest_batch and latest_batch.data_as_of else None,
        "stats": {
            "total": total,
            "system_candidate": system_count,
            "user_added": user_count,
            "risk_change": risk_count,
            "pending_review": pending_count,
            "completed": completed_count,
        },
        "items": [_item_payload(db, item, user.id) for item in items],
    }


@router.post("")
def add_research_item(
    req: AddResearchItemRequest,
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    """添加研究标的."""
    # Dedup: don't add same symbol twice for same user
    existing = (
        db.query(ResearchItem)
        .filter(ResearchItem.user_id == user.id, ResearchItem.symbol == req.symbol, ResearchItem.is_active.is_(True))
        .first()
    )
    if existing:
        # Preserve one active research record while appending the new source.
        if req.source_type != existing.source_type:
            batch = db.query(CandidateBatch).filter(CandidateBatch.id == req.candidate_batch_id).first() if req.candidate_batch_id else None
            if req.source_type == "system_candidate" and batch:
                existing.candidate_batch_id, existing.candidate_item_id = req.candidate_batch_id, req.candidate_item_id
                existing.strategy_version, existing.signal_date, existing.portfolio_mode = batch.strategy_version, batch.research_date, batch.portfolio_mode
                existing.source_type = "system_candidate"
            db.add(ResearchItemSourceEvent(research_item_id=existing.id, source_type=req.source_type, candidate_batch_id=req.candidate_batch_id, candidate_item_id=req.candidate_item_id, strategy_version=batch.strategy_version if batch else None, signal_date=batch.research_date if batch else None, source_description=req.added_reason))
            _event(db, existing, "source_merged", "已合并研究来源")
            db.commit()
        return {
            "id": existing.id,
            "symbol": existing.symbol,
            "message": "该股票已在研究清单中",
            "duplicate": True,
        }

    stock = _a_share_stock(db, req.symbol)
    _validate_candidate_reference(db, req, stock)
    stock_name = stock.name

    item = ResearchItem(
        user_id=user.id,
        symbol=req.symbol,
        stock_name=stock_name,
        source_type=req.source_type,
        candidate_batch_id=req.candidate_batch_id,
        candidate_item_id=req.candidate_item_id,
        added_reason=req.added_reason,
        research_status="priority_research" if req.source_type == "system_candidate" else "observe",
        planned_horizon=req.planned_horizon,
        user_note=req.user_note,
        strategy_version=(db.query(CandidateBatch).filter(CandidateBatch.id == req.candidate_batch_id).first().strategy_version if req.candidate_batch_id else None),
        signal_date=(db.query(CandidateBatch).filter(CandidateBatch.id == req.candidate_batch_id).first().research_date if req.candidate_batch_id else None),
    )
    db.add(item)
    db.flush()
    db.add(ResearchItemSourceEvent(research_item_id=item.id, source_type=req.source_type, candidate_batch_id=req.candidate_batch_id, candidate_item_id=req.candidate_item_id, source_description=req.added_reason))
    _event(db, item, "added", "已加入研究清单")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(ResearchItem).filter(
            ResearchItem.user_id == user.id,
            ResearchItem.symbol == req.symbol,
            ResearchItem.is_active.is_(True),
        ).first()
        if existing:
            return {"id": existing.id, "symbol": existing.symbol, "message": "该标的已在研究清单中", "duplicate": True}
        raise
    db.refresh(item)
    return {
        "id": item.id,
        "symbol": item.symbol,
        "stock_name": item.stock_name,
        "source_type": item.source_type,
        "research_status": item.research_status,
        "message": "已添加到研究清单",
        "duplicate": False,
    }


@router.patch("/{item_id}")
def update_research_item(
    item_id: int,
    req: UpdateResearchItemRequest,
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    """更新研究清单项目."""
    item = (
        db.query(ResearchItem)
        .filter(ResearchItem.id == item_id, ResearchItem.user_id == user.id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="研究清单项目不存在")
    if req.research_status is not None:
        if req.research_status not in _RESEARCH_STATUSES:
            raise HTTPException(status_code=422, detail="不支持的研究状态")
        before = item.research_status
        item.research_status = req.research_status
        if req.research_status == "completed": item.completed_at = datetime.utcnow()
        _event(db, item, "status_changed", "研究状态已更新", before, req.research_status)
    if req.planned_horizon is not None:
        if req.planned_horizon not in _HORIZONS:
            raise HTTPException(status_code=422, detail="计划周期仅支持 3、5 或 10 个交易日")
        item.planned_horizon = req.planned_horizon
    if req.user_note is not None:
        item.user_note = req.user_note
    if req.added_reason is not None:
        item.added_reason = req.added_reason
    db.commit()
    db.refresh(item)
    return {
        "id": item.id,
        "symbol": item.symbol,
        "research_status": item.research_status,
        "message": "已更新",
    }


@router.get("/events")
def list_research_events(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db), user=Depends(get_member_user)):
    rows = db.query(ResearchItemEvent, ResearchItem).join(ResearchItem, ResearchItem.id == ResearchItemEvent.research_item_id).filter(ResearchItem.user_id == user.id).order_by(ResearchItemEvent.created_at.desc()).limit(limit).all()
    return {"items": [{"id": event.id, "event_type": event.event_type, "symbol": item.symbol, "stock_name": item.stock_name, "description": event.description, "created_at": str(event.created_at), "actor_type": event.actor_type} for event, item in rows]}


@router.delete("/{item_id}")
def delete_research_item(
    item_id: int,
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    """从研究清单中移除."""
    item = (
        db.query(ResearchItem)
        .filter(ResearchItem.id == item_id, ResearchItem.user_id == user.id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="研究清单项目不存在")
    item.is_active = False
    _event(db, item, "archived", "已归档研究项")
    db.commit()
    return {"id": item_id, "message": "已从研究清单移除"}
