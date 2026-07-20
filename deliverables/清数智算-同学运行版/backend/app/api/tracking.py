"""User tracking, simulated positions, outcome progress, risks, and reviews."""
from __future__ import annotations

from datetime import date, datetime
import json

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import get_member_user
from app.db.session import get_db
from app.models.candidate import CandidateBatch, CandidateItem, RealizedOutcome
from app.models.daily_price import DailyPrice
from app.models.research_item import ResearchItem, ResearchItemSourceEvent
from app.models.stock import Stock
from app.models.tracking_record import TrackingEvent, TrackingRecord, TrackingReviewRecord, TrackingReviewTask, TrackingRiskAlert

router = APIRouter(prefix="/api/tracking", tags=["我的跟踪"])

TRACKING_TYPES = {"watch", "simulated_position", "manual_position"}
REVIEW_STATUSES = {"tracking", "pending_review", "reviewed"}
LIFECYCLE_STATUSES = {"active", "completed", "archived"}
RISK_ACTIONS = {"acknowledge", "resolve", "convert_to_review"}


def _tracking_dedupe_key(user_id: int, request: "CreateTrackingRequest") -> str:
    return f"{user_id}:{request.candidate_batch_id or '-'}:{request.candidate_item_id or '-'}:{request.symbol}:{request.tracking_type}"


class CreateTrackingRequest(BaseModel):
    symbol: str
    stock_name: str | None = None
    tracking_type: str = "watch"
    research_item_id: int | None = None
    candidate_batch_id: int | None = None
    candidate_item_id: int | None = None
    planned_entry_condition: str | None = None
    actual_entry_price: float | None = None
    actual_entry_date: str | None = None
    simulated_quantity: int | None = None
    planned_exit_condition: str | None = None


class UpdateTrackingRequest(BaseModel):
    tracking_type: str | None = None
    actual_entry_price: float | None = None
    actual_entry_date: str | None = None
    simulated_quantity: int | None = None
    planned_exit_condition: str | None = None
    review_status: str | None = None
    review_conclusion: str | None = None


class RiskActionRequest(BaseModel):
    action: str


class CreateReviewRequest(BaseModel):
    task_id: int | None = None
    conclusion: str = Field(..., min_length=1, max_length=5000)
    outcome_assessment: str | None = Field(None, max_length=40)
    lessons: str | None = Field(None, max_length=5000)


def _owned_record(db: Session, user_id: int, record_id: int) -> TrackingRecord:
    record = db.query(TrackingRecord).filter(TrackingRecord.id == record_id, TrackingRecord.user_id == user_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="跟踪记录不存在")
    return record


def _validate_references(db: Session, user_id: int, req: CreateTrackingRequest) -> Stock:
    if req.tracking_type not in TRACKING_TYPES:
        raise HTTPException(status_code=422, detail="不支持的跟踪类型")
    stock = db.query(Stock).filter(Stock.symbol == req.symbol, Stock.market == "A_SHARE").first()
    if not stock:
        raise HTTPException(status_code=422, detail="仅支持已标准化的A股标的")
    if req.research_item_id is not None:
        research = db.query(ResearchItem).filter(ResearchItem.id == req.research_item_id, ResearchItem.user_id == user_id).first()
        if not research or research.symbol != req.symbol:
            raise HTTPException(status_code=422, detail="研究清单引用无权访问或股票代码不一致")
    if req.candidate_item_id is not None:
        candidate = db.query(CandidateItem).filter(CandidateItem.id == req.candidate_item_id).first()
        if not candidate or candidate.symbol != req.symbol or candidate.batch_id != req.candidate_batch_id:
            raise HTTPException(status_code=422, detail="候选批次、候选项与股票代码不一致")
    elif req.candidate_batch_id is not None:
        raise HTTPException(status_code=422, detail="候选批次必须与候选项一起提供")
    return stock


def _ensure_research_item(db: Session, user_id: int, req: CreateTrackingRequest, stock: Stock) -> ResearchItem:
    if req.research_item_id is not None:
        return db.query(ResearchItem).filter(
            ResearchItem.id == req.research_item_id,
            ResearchItem.user_id == user_id,
            ResearchItem.symbol == req.symbol,
            ResearchItem.is_active.is_(True),
        ).one()
    item = db.query(ResearchItem).filter(
        ResearchItem.user_id == user_id,
        ResearchItem.symbol == req.symbol,
        ResearchItem.is_active.is_(True),
    ).order_by(ResearchItem.id.desc()).first()
    if item is not None:
        return item
    source_type = "system_candidate" if req.candidate_item_id is not None else "user_added"
    item = ResearchItem(
        user_id=user_id, symbol=req.symbol, stock_name=stock.name, source_type=source_type,
        candidate_batch_id=req.candidate_batch_id, candidate_item_id=req.candidate_item_id,
        added_reason=req.planned_entry_condition or "由跟踪入口创建研究对象",
        research_status="observe", is_active=True,
    )
    db.add(item)
    db.flush()
    db.add(ResearchItemSourceEvent(
        research_item_id=item.id, source_type=source_type,
        candidate_batch_id=req.candidate_batch_id, candidate_item_id=req.candidate_item_id,
        source_description="tracking_create_integrity_link",
    ))
    return item


def _add_event(db: Session, record: TrackingRecord, event_type: str, title: str, description: str | None, dedupe_key: str, metadata: dict | None = None) -> TrackingEvent:
    existing = db.query(TrackingEvent).filter(TrackingEvent.user_id == record.user_id, TrackingEvent.tracking_id == record.id, TrackingEvent.dedupe_key == dedupe_key).first()
    if existing:
        return existing
    event = TrackingEvent(user_id=record.user_id, tracking_id=record.id, event_type=event_type, title=title, description=description, dedupe_key=dedupe_key, metadata_json=json.dumps(metadata or {}, ensure_ascii=False, sort_keys=True))
    db.add(event)
    return event


def _event_payload(event: TrackingEvent) -> dict:
    try:
        metadata = json.loads(event.metadata_json or "{}")
    except (TypeError, json.JSONDecodeError):
        metadata = {}
    return {"id": event.id, "tracking_id": event.tracking_id, "event_type": event.event_type, "event_time": event.event_time.isoformat() if event.event_time else None, "title": event.title, "description": event.description, "metadata": metadata}


def _ensure_final_review(db: Session, record: TrackingRecord) -> TrackingReviewTask:
    task = db.query(TrackingReviewTask).filter(TrackingReviewTask.user_id == record.user_id, TrackingReviewTask.tracking_id == record.id, TrackingReviewTask.horizon == 0).first()
    if not task:
        task = TrackingReviewTask(user_id=record.user_id, tracking_id=record.id, horizon=0, status="pending", due_at=datetime.now())
        db.add(task)
        _add_event(db, record, "review_task_created", "最终复盘任务已创建", "跟踪完成后需要记录最终研究结论。", "review-task-final")
    risk = db.query(TrackingRiskAlert).filter(TrackingRiskAlert.user_id == record.user_id, TrackingRiskAlert.tracking_id == record.id, TrackingRiskAlert.dedupe_key == "review-due-final").first()
    if not risk:
        db.add(TrackingRiskAlert(user_id=record.user_id, tracking_id=record.id, risk_type="review_due", severity="notice", status="open", description="跟踪已完成，最终复盘结论尚未保存。", evidence_json=json.dumps({"source": "tracking_completed", "completed_at": record.completed_at.isoformat() if record.completed_at else None}, ensure_ascii=False), dedupe_key="review-due-final"))
        _add_event(db, record, "risk_triggered", "复盘到期提醒", "跟踪已完成，最终复盘结论尚未保存。", "risk-review-due-final")
    record.review_status = "pending_review"
    return task


def _latest_prices(db: Session, symbols: list[str]) -> dict[str, float]:
    if not symbols:
        return {}
    ranked = db.query(DailyPrice.stock_id, DailyPrice.close, func.row_number().over(partition_by=DailyPrice.stock_id, order_by=DailyPrice.trade_date.desc()).label("rn")).join(Stock, Stock.id == DailyPrice.stock_id).filter(Stock.symbol.in_(symbols)).subquery()
    prices = db.query(ranked).filter(ranked.c.rn == 1).all()
    stock_map = dict(db.query(Stock.id, Stock.symbol).filter(Stock.symbol.in_(symbols)).all())
    return {stock_map[row.stock_id]: row.close for row in prices if row.stock_id in stock_map}


def _record_payload(item: TrackingRecord, latest_price: float | None = None, *, batch: CandidateBatch | None = None, candidate: CandidateItem | None = None, stock: Stock | None = None, next_open_outcome: RealizedOutcome | None = None) -> dict:
    return {
        "id": item.id, "symbol": item.symbol, "stock_name": item.stock_name, "tracking_type": item.tracking_type,
        "research_item_id": item.research_item_id, "candidate_batch_id": item.candidate_batch_id, "candidate_item_id": item.candidate_item_id,
        "planned_entry_condition": item.planned_entry_condition, "actual_entry_price": item.actual_entry_price,
        "actual_entry_date": item.actual_entry_date.isoformat() if item.actual_entry_date else None, "simulated_quantity": item.simulated_quantity,
        "planned_exit_condition": item.planned_exit_condition, "review_status": item.review_status, "review_conclusion": item.review_conclusion,
        "t3_outcome_status": item.t3_outcome_status, "t5_outcome_status": item.t5_outcome_status, "t10_outcome_status": item.t10_outcome_status,
        "next_open_outcome_status": next_open_outcome.result_status if next_open_outcome else None,
        "next_open_actual_return": next_open_outcome.actual_return if next_open_outcome and next_open_outcome.result_status == "available" else None,
        "lifecycle_status": item.lifecycle_status, "is_archived": item.is_archived,
        "completed_at": item.completed_at.isoformat() if item.completed_at else None, "archived_at": item.archived_at.isoformat() if item.archived_at else None,
        "candidate_research_date": batch.research_date.isoformat() if batch else None,
        "sector": candidate.sector if candidate else ((stock.sector or stock.industry) if stock else None),
        "candidate_reasons": list(candidate.positive_reasons or []) if candidate else [],
        "latest_price": latest_price, "created_at": item.created_at.isoformat() if item.created_at else None, "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    }


@router.get("")
def list_tracking(tracking_type: str | None = None, review_status: str | None = None, status: str = Query("active"), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db), user=Depends(get_member_user)):
    if status not in LIFECYCLE_STATUSES | {"all"}:
        raise HTTPException(status_code=422, detail="不支持的生命周期状态")
    query = db.query(TrackingRecord).filter(TrackingRecord.user_id == user.id)
    if status != "all":
        query = query.filter(TrackingRecord.lifecycle_status == status)
    if tracking_type:
        query = query.filter(TrackingRecord.tracking_type == tracking_type)
    if review_status:
        query = query.filter(TrackingRecord.review_status == review_status)
    total = query.count()
    items = query.order_by(TrackingRecord.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    prices = _latest_prices(db, [item.symbol for item in items])
    batch_ids = {item.candidate_batch_id for item in items if item.candidate_batch_id}
    candidate_ids = {item.candidate_item_id for item in items if item.candidate_item_id}
    symbols = {item.symbol for item in items}
    batches = {row.id: row for row in db.query(CandidateBatch).filter(CandidateBatch.id.in_(batch_ids)).all()} if batch_ids else {}
    candidates = {row.id: row for row in db.query(CandidateItem).filter(CandidateItem.id.in_(candidate_ids)).all()} if candidate_ids else {}
    next_open_outcomes = {row.candidate_item_id: row for row in db.query(RealizedOutcome).filter(RealizedOutcome.candidate_item_id.in_(candidate_ids), RealizedOutcome.horizon == "NEXT_OPEN", RealizedOutcome.return_protocol_version == "v2").all()} if candidate_ids else {}
    stocks = {row.symbol: row for row in db.query(Stock).filter(Stock.symbol.in_(symbols), Stock.market == "A_SHARE").all()} if symbols else {}
    payloads = [_record_payload(item, prices.get(item.symbol), batch=batches.get(item.candidate_batch_id), candidate=candidates.get(item.candidate_item_id), stock=stocks.get(item.symbol), next_open_outcome=next_open_outcomes.get(item.candidate_item_id)) for item in items]
    return {"total": total, "page": page, "page_size": page_size, "total_pages": (total + page_size - 1) // page_size if page_size else 1, "items": payloads}


@router.post("")
def create_tracking(req: CreateTrackingRequest, db: Session = Depends(get_db), user=Depends(get_member_user)):
    stock = _validate_references(db, user.id, req)
    existing = db.query(TrackingRecord).filter(TrackingRecord.user_id == user.id, TrackingRecord.candidate_batch_id == req.candidate_batch_id, TrackingRecord.candidate_item_id == req.candidate_item_id, TrackingRecord.symbol == req.symbol, TrackingRecord.tracking_type == req.tracking_type, TrackingRecord.lifecycle_status != "archived").first()
    if existing:
        return {"id": existing.id, "symbol": existing.symbol, "message": "该标的已在同类跟踪中", "duplicate": True}
    try:
        actual_entry_date = date.fromisoformat(req.actual_entry_date) if req.actual_entry_date else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="实际加入日期格式应为YYYY-MM-DD") from exc
    research_item = _ensure_research_item(db, user.id, req, stock)
    dedupe_key = _tracking_dedupe_key(user.id, req)
    record = TrackingRecord(user_id=user.id, symbol=req.symbol, stock_name=stock.name, tracking_type=req.tracking_type, research_item_id=research_item.id, candidate_batch_id=req.candidate_batch_id, candidate_item_id=req.candidate_item_id, planned_entry_condition=req.planned_entry_condition, actual_entry_price=req.actual_entry_price, actual_entry_date=actual_entry_date, simulated_quantity=req.simulated_quantity, planned_exit_condition=req.planned_exit_condition, review_status="tracking", lifecycle_status="active", is_archived=False, active_dedupe_key=dedupe_key)
    db.add(record)
    db.flush()
    _add_event(db, record, "tracking_added", "加入跟踪", "已加入研究跟踪，后续结果仅用于研究复盘。", "tracking-added", {"tracking_type": record.tracking_type, "symbol": record.symbol})
    if record.tracking_type == "simulated_position":
        _add_event(db, record, "simulated_position_created", "创建模拟持仓", "已建立模拟持仓记录，不会执行真实交易。", "simulated-position-created", {"simulated_quantity": record.simulated_quantity})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(TrackingRecord).filter(TrackingRecord.active_dedupe_key == dedupe_key).first()
        if existing:
            return {"id": existing.id, "symbol": existing.symbol, "message": "该标的已在同类跟踪中", "duplicate": True}
        raise
    return {"id": record.id, "symbol": record.symbol, "message": "已加入跟踪", "duplicate": False}


@router.get("/events/recent")
def recent_events(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db), user=Depends(get_member_user)):
    events = db.query(TrackingEvent).filter(TrackingEvent.user_id == user.id).order_by(TrackingEvent.event_time.desc()).limit(limit).all()
    return {"items": [_event_payload(event) for event in events]}


@router.get("/risks")
def list_risks(status: str = Query("open"), db: Session = Depends(get_db), user=Depends(get_member_user)):
    query = db.query(TrackingRiskAlert).filter(TrackingRiskAlert.user_id == user.id)
    if status != "all":
        query = query.filter(TrackingRiskAlert.status == status)
    risks = query.order_by(TrackingRiskAlert.triggered_at.desc()).all()
    records = {row.id: row for row in db.query(TrackingRecord).filter(TrackingRecord.id.in_([r.tracking_id for r in risks])).all()} if risks else {}
    return {"items": [{"id": risk.id, "tracking_id": risk.tracking_id, "symbol": records.get(risk.tracking_id).symbol if records.get(risk.tracking_id) else None, "stock_name": records.get(risk.tracking_id).stock_name if records.get(risk.tracking_id) else None, "risk_type": risk.risk_type, "severity": risk.severity, "status": risk.status, "triggered_at": risk.triggered_at.isoformat() if risk.triggered_at else None, "description": risk.description, "trigger_value": risk.trigger_value, "threshold_value": risk.threshold_value} for risk in risks]}


@router.patch("/risks/{risk_id}")
def act_on_risk(risk_id: int, req: RiskActionRequest, db: Session = Depends(get_db), user=Depends(get_member_user)):
    if req.action not in RISK_ACTIONS:
        raise HTTPException(status_code=422, detail="不支持的风险操作")
    risk = db.query(TrackingRiskAlert).filter(TrackingRiskAlert.id == risk_id, TrackingRiskAlert.user_id == user.id).first()
    if not risk:
        raise HTTPException(status_code=404, detail="风险提醒不存在")
    record = _owned_record(db, user.id, risk.tracking_id)
    now = datetime.now()
    if req.action == "acknowledge":
        risk.status, risk.acknowledged_at = "acknowledged", now
        _add_event(db, record, "risk_acknowledged", "风险提醒已确认", risk.description, f"risk-{risk.id}-acknowledged")
    elif req.action == "resolve":
        risk.status, risk.resolved_at = "resolved", now
        _add_event(db, record, "risk_resolved", "风险提醒已解决", risk.description, f"risk-{risk.id}-resolved")
    else:
        risk.status, risk.acknowledged_at = "acknowledged", now
        task = db.query(TrackingReviewTask).filter(TrackingReviewTask.user_id == user.id, TrackingReviewTask.tracking_id == record.id, TrackingReviewTask.horizon == 0).first()
        if not task:
            task = TrackingReviewTask(user_id=user.id, tracking_id=record.id, horizon=0, status="pending")
            db.add(task)
        else:
            task.status, task.completed_at = "pending", None
        record.review_status = "pending_review"
        _add_event(db, record, "review_task_created", "已转为风险复盘任务", risk.description, f"risk-{risk.id}-review-task")
    db.commit()
    return {"id": risk.id, "status": risk.status, "action": req.action}


@router.post("/outcomes/backfill")
def backfill_outcomes(db: Session = Depends(get_db), user=Depends(get_member_user)):
    from app.services.outcome_backfill import backfill_v2_outcomes

    result = backfill_v2_outcomes(db)
    return {**result, "backfilled": result["updated"]}


@router.get("/{record_id}/events")
def record_events(record_id: int, db: Session = Depends(get_db), user=Depends(get_member_user)):
    _owned_record(db, user.id, record_id)
    events = db.query(TrackingEvent).filter(TrackingEvent.user_id == user.id, TrackingEvent.tracking_id == record_id).order_by(TrackingEvent.event_time.desc()).all()
    return {"items": [_event_payload(event) for event in events]}


@router.get("/{record_id}/detail")
def tracking_detail(record_id: int, db: Session = Depends(get_db), user=Depends(get_member_user)):
    record = _owned_record(db, user.id, record_id)
    batch = db.query(CandidateBatch).filter(CandidateBatch.id == record.candidate_batch_id).first() if record.candidate_batch_id else None
    candidate = db.query(CandidateItem).filter(CandidateItem.id == record.candidate_item_id).first() if record.candidate_item_id else None
    next_open_outcome = db.query(RealizedOutcome).filter(RealizedOutcome.candidate_item_id == record.candidate_item_id, RealizedOutcome.horizon == "NEXT_OPEN", RealizedOutcome.return_protocol_version == "v2").first() if record.candidate_item_id else None
    stock = db.query(Stock).filter(Stock.symbol == record.symbol, Stock.market == "A_SHARE").first()
    events = db.query(TrackingEvent).filter(TrackingEvent.user_id == user.id, TrackingEvent.tracking_id == record.id).order_by(TrackingEvent.event_time.desc()).all()
    risks = db.query(TrackingRiskAlert).filter(TrackingRiskAlert.user_id == user.id, TrackingRiskAlert.tracking_id == record.id).order_by(TrackingRiskAlert.triggered_at.desc()).all()
    tasks = db.query(TrackingReviewTask).filter(TrackingReviewTask.user_id == user.id, TrackingReviewTask.tracking_id == record.id).order_by(TrackingReviewTask.horizon).all()
    reviews = db.query(TrackingReviewRecord).filter(TrackingReviewRecord.user_id == user.id, TrackingReviewRecord.tracking_id == record.id).order_by(TrackingReviewRecord.created_at.desc()).all()
    return {"record": _record_payload(record, batch=batch, candidate=candidate, stock=stock, next_open_outcome=next_open_outcome), "events": [_event_payload(event) for event in events], "risks": [{"id": r.id, "risk_type": r.risk_type, "severity": r.severity, "status": r.status, "description": r.description, "triggered_at": r.triggered_at.isoformat() if r.triggered_at else None} for r in risks], "review_tasks": [{"id": t.id, "horizon": t.horizon, "status": t.status, "due_at": t.due_at.isoformat() if t.due_at else None, "completed_at": t.completed_at.isoformat() if t.completed_at else None} for t in tasks], "reviews": [{"id": r.id, "task_id": r.task_id, "conclusion": r.conclusion, "outcome_assessment": r.outcome_assessment, "lessons": r.lessons, "created_at": r.created_at.isoformat() if r.created_at else None} for r in reviews]}


@router.post("/{record_id}/reviews")
def create_review(record_id: int, req: CreateReviewRequest, db: Session = Depends(get_db), user=Depends(get_member_user)):
    record = _owned_record(db, user.id, record_id)
    task = None
    if req.task_id is not None:
        task = db.query(TrackingReviewTask).filter(TrackingReviewTask.id == req.task_id, TrackingReviewTask.user_id == user.id, TrackingReviewTask.tracking_id == record.id).first()
        if not task:
            raise HTTPException(status_code=404, detail="复盘任务不存在")
    review = db.query(TrackingReviewRecord).filter(TrackingReviewRecord.user_id == user.id, TrackingReviewRecord.tracking_id == record.id, TrackingReviewRecord.task_id == task.id).first() if task else None
    if review:
        review.conclusion, review.outcome_assessment, review.lessons = req.conclusion, req.outcome_assessment, req.lessons
    else:
        review = TrackingReviewRecord(user_id=user.id, tracking_id=record.id, task_id=task.id if task else None, conclusion=req.conclusion, outcome_assessment=req.outcome_assessment, lessons=req.lessons)
        db.add(review)
    if task:
        task.status, task.completed_at = "completed", datetime.now()
    record.review_status, record.review_conclusion = "reviewed", req.conclusion
    db.flush()
    _add_event(db, record, "review_completed", "复盘已完成", req.conclusion, f"review-{review.id}-completed", {"review_id": review.id, "task_id": review.task_id})
    db.commit()
    return {"id": review.id, "tracking_id": record.id, "message": "复盘已保存"}


@router.post("/{record_id}/complete")
def complete_tracking(record_id: int, db: Session = Depends(get_db), user=Depends(get_member_user)):
    record = _owned_record(db, user.id, record_id)
    if record.lifecycle_status == "archived":
        raise HTTPException(status_code=409, detail="已归档记录不能直接标记完成")
    if record.lifecycle_status == "completed":
        _ensure_final_review(db, record)
        db.commit()
        return {"id": record.id, "status": "completed", "duplicate": True}
    record.lifecycle_status, record.completed_at = "completed", datetime.now()
    _add_event(db, record, "tracking_completed", "跟踪已完成", "研究跟踪已结束，记录仍可查询和复盘。", "tracking-completed")
    _ensure_final_review(db, record)
    db.commit()
    return {"id": record.id, "status": "completed", "duplicate": False}


@router.patch("/{record_id}")
def update_tracking(record_id: int, req: UpdateTrackingRequest, db: Session = Depends(get_db), user=Depends(get_member_user)):
    record = _owned_record(db, user.id, record_id)
    old_type = record.tracking_type
    if req.tracking_type is not None:
        if req.tracking_type not in TRACKING_TYPES:
            raise HTTPException(status_code=422, detail="不支持的跟踪类型")
        record.tracking_type = req.tracking_type
    if req.actual_entry_price is not None:
        record.actual_entry_price = req.actual_entry_price
    if req.actual_entry_date is not None:
        try:
            record.actual_entry_date = date.fromisoformat(req.actual_entry_date)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="实际加入日期格式应为YYYY-MM-DD") from exc
    if req.simulated_quantity is not None:
        record.simulated_quantity = req.simulated_quantity
    if req.planned_exit_condition is not None:
        record.planned_exit_condition = req.planned_exit_condition
    if req.review_status is not None:
        if req.review_status not in REVIEW_STATUSES:
            raise HTTPException(status_code=422, detail="不支持的复盘状态")
        record.review_status = req.review_status
    if req.review_conclusion is not None:
        record.review_conclusion = req.review_conclusion
    if req.tracking_type is not None and req.tracking_type != old_type:
        record.active_dedupe_key = f"{record.user_id}:{record.candidate_batch_id or '-'}:{record.candidate_item_id or '-'}:{record.symbol}:{record.tracking_type}"
        _add_event(db, record, "tracking_mode_changed", "跟踪方式已变更", "跟踪方式发生变化，历史记录继续保留。", f"tracking-mode-{old_type}-to-{req.tracking_type}", {"from": old_type, "to": req.tracking_type})
    db.commit()
    return {"id": record.id, "message": "已更新"}


@router.delete("/{record_id}")
def archive_tracking(record_id: int, db: Session = Depends(get_db), user=Depends(get_member_user)):
    record = _owned_record(db, user.id, record_id)
    if record.lifecycle_status == "archived":
        return {"id": record.id, "status": "archived", "duplicate": True, "message": "跟踪记录已归档"}
    record.lifecycle_status, record.is_archived, record.archived_at, record.active_dedupe_key = "archived", True, datetime.now(), None
    _add_event(db, record, "tracking_archived", "跟踪记录已归档", "归档后仍保留历史证据和复盘记录。", "tracking-archived")
    db.commit()
    return {"id": record.id, "status": "archived", "duplicate": False, "message": "跟踪记录已归档"}
