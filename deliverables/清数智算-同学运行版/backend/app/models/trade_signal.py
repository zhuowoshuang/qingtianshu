from sqlalchemy import Column, Integer, String, Date, Float, ForeignKey, DateTime, func, JSON, Index
from app.db.base import Base


class TradeSignal(Base):
    __tablename__ = "trade_signals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    stock_id = Column(Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False, index=True)
    signal_date = Column(Date, nullable=False, index=True)
    signal_type = Column(String(20), nullable=False)
    signal_strength = Column(Integer)
    suggested_position = Column(Float)
    entry_price = Column(Float)
    target_price = Column(Float)
    stop_loss_price = Column(Float)
    holding_period = Column(String(50))
    signal_source = Column(String(32), default="unknown_legacy", nullable=True)
    calculation_mode = Column(String(32), nullable=False, default="unknown")
    completeness_score = Column(Float, nullable=True)
    missing_fields = Column(JSON, nullable=True)
    batch_id = Column(String(80), nullable=True, index=True)
    as_of = Column(Date, nullable=True, index=True)
    signal_scope = Column(String(32), nullable=False, default="research_only")
    logic_json = Column(JSON)
    risk_json = Column(JSON)
    status = Column(String(20), default="ACTIVE")
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (Index("idx_signal_stock_date", "stock_id", "signal_date"),)
