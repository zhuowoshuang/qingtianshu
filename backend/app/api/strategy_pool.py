"""策略股票池 API（真实接口驱动，禁止预设股票）。

GET /api/strategy-pools
返回四方案分组结构，items 全部来自真实数据库字段筛选；
无真实数据 → items=[]，scheme.status="NOT_READY"，绝不填充样例股票。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.strategy_pool import build_strategy_pools

router = APIRouter(prefix="/api/strategy-pools", tags=["策略股票池"])


@router.get("")
def get_strategy_pools(
    scheme_limit: int = Query(20, ge=1, le=50, description="每个方案最多返回的标的数"),
    db: Session = Depends(get_db),
):
    """返回策略股票池完整数据。

    契约见 docs/strategy-pool-contract.md。
    所有股票必须来自真实数据库；无真实数据返回空数组而非样例。
    """
    return build_strategy_pools(db, scheme_limit=scheme_limit)
