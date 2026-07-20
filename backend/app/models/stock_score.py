from sqlalchemy import Column, Integer, String, Date, Float, ForeignKey, DateTime, func, Index, CheckConstraint, JSON
from app.db.base import Base


class StockScore(Base):
    __tablename__ = "stock_scores"

    id = Column(Integer, primary_key=True, autoincrement=True)
    stock_id = Column(Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False, index=True)
    score_date = Column(Date, nullable=False, index=True)
    total_score = Column(Float)
    quality_score = Column(Float)
    valuation_score = Column(Float)
    growth_score = Column(Float)
    trend_score = Column(Float)
    risk_score = Column(Float)
    rating = Column(String(20))
    score_source = Column(String(32), default="unknown_legacy", nullable=True)
    calculation_mode = Column(String(32), nullable=False, default="unknown")
    completeness_score = Column(Float, nullable=True)
    missing_fields = Column(JSON, nullable=True)
    batch_id = Column(String(80), nullable=True, index=True)
    as_of = Column(Date, nullable=True, index=True)
    method_version = Column(String(40), nullable=False, default="score_v2_pti")
    input_data_version = Column(String(160), nullable=True)
    reason_summary = Column(String(500))
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("idx_score_stock_date", "stock_id", "score_date", unique=True),
        CheckConstraint("total_score >= 0 AND total_score <= 100", name="ck_total_score_range"),
        CheckConstraint("quality_score >= 0 AND quality_score <= 30", name="ck_quality_score_range"),
        CheckConstraint("valuation_score >= 0 AND valuation_score <= 20", name="ck_valuation_score_range"),
        CheckConstraint("growth_score >= 0 AND growth_score <= 20", name="ck_growth_score_range"),
        CheckConstraint("trend_score >= 0 AND trend_score <= 20", name="ck_trend_score_range"),
        CheckConstraint("risk_score >= 0 AND risk_score <= 10", name="ck_risk_score_range"),
    )
