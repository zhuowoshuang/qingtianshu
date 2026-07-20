"""Read-only validation APIs for persisted daily candidate batches."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.auth import get_member_user
from app.db.session import get_db
from app.services.candidate_loop import (
    STRATEGY_VERSION,
    get_strategy_validation_replay,
    list_strategy_validation_replays,
    summarize_strategy_validation,
)

router = APIRouter(prefix="/api/strategy-validation", tags=["strategy-validation"])


def _validate_strategy_version(strategy_version: str | None) -> None:
    if strategy_version and strategy_version != STRATEGY_VERSION:
        raise HTTPException(status_code=422, detail={"code": "UNSUPPORTED_STRATEGY_VERSION", "message": "当前仅支持每日候选的次日开盘规则策略。"})


@router.get("/summary")
def strategy_validation_summary(
    portfolio_mode: str = Query("concentrated"),
    strategy_version: str | None = Query(None),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    _validate_strategy_version(strategy_version)
    try:
        return summarize_strategy_validation(db, portfolio_mode=portfolio_mode, start_date=start_date, end_date=end_date)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "INVALID_VALIDATION_QUERY", "message": str(exc)}) from exc


@router.get("/replays")
def strategy_validation_replays(
    portfolio_mode: str = Query("concentrated"),
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    try:
        return list_strategy_validation_replays(db, portfolio_mode=portfolio_mode)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "INVALID_PORTFOLIO_MODE", "message": str(exc)}) from exc


@router.get("/replays/{batch_id}")
def strategy_validation_replay(
    batch_id: int,
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    try:
        return get_strategy_validation_replay(db, batch_id=batch_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": "VALIDATION_REPLAY_BATCH_NOT_AVAILABLE", "message": "该批次不满足策略验证回放条件。"}) from exc
