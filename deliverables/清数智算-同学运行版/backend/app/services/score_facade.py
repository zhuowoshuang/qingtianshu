"""评分口径 Facade — 统一正式评分与快照评分的入口区分

问题背景:
- backend/app/services/scoring.py 旧五维评分系统（正式评分）
- backend/app/services/data_provider/simplified_score.py 新简化评分（快照评分）
- /stocks、/free-stocks、个股详情、报告、Dashboard 可能显示不同评分口径

规则:
- scoring.py 五维评分作为正式评分唯一入口
- simplified_score.py 不再被称为正式评分，仅用于 free-stocks 临时快照
- 所有 API 输出分清 formal_score 和 snapshot_score
- 同一只股票正式评分在不同页面必须一致
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class ScoreKind(str, Enum):
    FORMAL = "formal"
    SNAPSHOT = "snapshot"
    DEMO = "demo"
    DATA_INSUFFICIENT = "data_insufficient"


@dataclass
class ScoreView:
    symbol: str
    score: Optional[float]
    score_kind: ScoreKind
    score_label: str
    score_version: Optional[str]
    source: Optional[str]
    data_quality: str
    missing_fields: list[str] = field(default_factory=list)
    rating: str = ""
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "score": self.score,
            "score_kind": self.score_kind.value,
            "score_label": self.score_label,
            "score_version": self.score_version,
            "source": self.source,
            "data_quality": self.data_quality,
            "missing_fields": self.missing_fields,
            "rating": self.rating,
            "warnings": self.warnings,
        }


# 标签文案（前端也用同一套口径）
FORMAL_SCORE_LABEL = "正式观察分"
SNAPSHOT_SCORE_LABEL = "快照观察分"
DEMO_SCORE_LABEL = "演示观察分"
DATA_INSUFFICIENT_LABEL = "正式观察分待生成"


def get_formal_score_view(db, symbol: str) -> ScoreView:
    """只读取正式五维评分（来自 StockScore 表，scoring.py 写入）。

    - 不读 simplified_score
    - 无正式评分时返回 DATA_INSUFFICIENT，不 fallback 到快照分
    """
    from app.models.stock import Stock
    from app.models.stock_score import StockScore

    stock = db.query(Stock).filter(Stock.symbol == symbol).first()
    if not stock:
        return ScoreView(
            symbol=symbol, score=None, score_kind=ScoreKind.DATA_INSUFFICIENT,
            score_label=DATA_INSUFFICIENT_LABEL, score_version=None,
            source=None, data_quality="stock_not_found", missing_fields=["stock"],
        )

    latest = (
        db.query(StockScore)
        .filter(StockScore.stock_id == stock.id)
        .order_by(StockScore.score_date.desc())
        .first()
    )
    if not latest:
        return ScoreView(
            symbol=symbol, score=None, score_kind=ScoreKind.DATA_INSUFFICIENT,
            score_label=DATA_INSUFFICIENT_LABEL, score_version=None,
            source=None, data_quality="no_formal_score", missing_fields=["formal_score"],
        )

    return ScoreView(
        symbol=symbol,
        score=float(latest.total_score) if latest.total_score is not None else None,
        score_kind=ScoreKind.FORMAL,
        score_label=FORMAL_SCORE_LABEL,
        score_version="formal_five_dim_v1",
        source=latest.score_source,
        data_quality="formal",
        rating=latest.rating or "",
    )


def get_snapshot_score_view(
    symbol: str,
    score: Optional[float],
    *,
    rating: str = "",
    source: Optional[str] = None,
    data_quality: str = "snapshot",
    missing_fields: Optional[list[str]] = None,
    warnings: Optional[list[str]] = None,
) -> ScoreView:
    """只用于临时快照观察，不得进入正式信号/报告。

    - 不覆盖 formal score
    - 前端展示必须标"快照观察分"
    """
    kind = ScoreKind.DATA_INSUFFICIENT if score is None else ScoreKind.SNAPSHOT
    label = DATA_INSUFFICIENT_LABEL if score is None else SNAPSHOT_SCORE_LABEL
    return ScoreView(
        symbol=symbol,
        score=float(score) if score is not None else None,
        score_kind=kind,
        score_label=label,
        score_version="simplified_snapshot_v1",
        source=source,
        data_quality=data_quality,
        missing_fields=missing_fields or [],
        rating=rating,
        warnings=warnings or [],
    )
