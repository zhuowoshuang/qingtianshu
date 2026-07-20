from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, Text, Float, Boolean, Index, func, text
from app.db.base import Base


class ResearchItem(Base):
    """用户研究清单"""
    __tablename__ = "research_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    stock_name = Column(String(100), nullable=True)
    source_type = Column(String(30), nullable=False, default="user_added",
                         comment="来源: system_candidate / user_added / risk_change / historical_candidate")
    candidate_batch_id = Column(Integer, ForeignKey("candidate_batches.id"), nullable=True)
    candidate_item_id = Column(Integer, ForeignKey("candidate_items.id"), nullable=True)
    added_reason = Column(Text, nullable=True, comment="加入原因")
    research_status = Column(String(30), nullable=False, default="observe",
                             comment="研究状态: priority_research / observe / risk_review / pending_review / completed")
    planned_horizon = Column(String(10), nullable=True, comment="计划研究周期: 3 / 5 / 10")
    user_note = Column(Text, nullable=True, comment="用户备注")
    strategy_version = Column(String(80), nullable=True)
    signal_date = Column(Date, nullable=True)
    target_open_date = Column(Date, nullable=True)
    portfolio_mode = Column(String(20), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    completed_at = Column(DateTime, nullable=True)
    added_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("idx_research_item_user_symbol_active", "user_id", "symbol", "is_active"),
        Index(
            "uq_research_item_active_user_symbol",
            "user_id", "symbol",
            unique=True,
            sqlite_where=text("is_active = 1"),
            postgresql_where=text("is_active IS TRUE"),
        ),
    )


class ResearchItemSourceEvent(Base):
    __tablename__ = "research_item_source_events"
    id = Column(Integer, primary_key=True, autoincrement=True)
    research_item_id = Column(Integer, ForeignKey("research_items.id", ondelete="CASCADE"), nullable=False, index=True)
    source_type = Column(String(30), nullable=False)
    candidate_batch_id = Column(Integer, ForeignKey("candidate_batches.id"), nullable=True)
    candidate_item_id = Column(Integer, ForeignKey("candidate_items.id"), nullable=True)
    strategy_version = Column(String(80), nullable=True)
    signal_date = Column(Date, nullable=True)
    source_description = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)


class ResearchItemEvent(Base):
    __tablename__ = "research_item_events"
    id = Column(Integer, primary_key=True, autoincrement=True)
    research_item_id = Column(Integer, ForeignKey("research_items.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(String(40), nullable=False)
    before_status = Column(String(30), nullable=True)
    after_status = Column(String(30), nullable=True)
    description = Column(Text, nullable=True)
    actor_type = Column(String(20), nullable=False, default="user")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
