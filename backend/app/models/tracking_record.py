from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text, Float, UniqueConstraint, func
from app.db.base import Base


class TrackingRecord(Base):
    """用户跟踪和模拟持仓"""
    __tablename__ = "tracking_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    research_item_id = Column(Integer, ForeignKey("research_items.id"), nullable=True, index=True)
    candidate_batch_id = Column(Integer, ForeignKey("candidate_batches.id"), nullable=True)
    candidate_item_id = Column(Integer, ForeignKey("candidate_items.id"), nullable=True)
    symbol = Column(String(20), nullable=False, index=True)
    stock_name = Column(String(100), nullable=True)
    tracking_type = Column(String(30), nullable=False, default="watch",
                           comment="跟踪类型: watch / simulated_position / manual_position")
    planned_entry_condition = Column(Text, nullable=True, comment="计划入场条件")
    actual_entry_price = Column(Float, nullable=True, comment="实际入场价格")
    actual_entry_date = Column(Date, nullable=True, comment="实际入场日期")
    simulated_quantity = Column(Integer, nullable=True, comment="模拟持仓数量")
    planned_exit_condition = Column(Text, nullable=True, comment="计划退出条件")
    review_status = Column(String(30), nullable=False, default="tracking",
                           comment="复盘状态: tracking / pending_review / reviewed")
    review_conclusion = Column(Text, nullable=True, comment="复盘结论")
    t3_outcome_status = Column(String(30), nullable=True,
                               comment="T+3结果: pending / available / waiting")
    t5_outcome_status = Column(String(30), nullable=True,
                               comment="T+5结果: pending / available / waiting")
    t10_outcome_status = Column(String(30), nullable=True,
                                comment="T+10结果: pending / available / waiting")
    lifecycle_status = Column(String(20), nullable=False, default="active", index=True)
    active_dedupe_key = Column(String(180), nullable=True, unique=True, index=True)
    is_archived = Column(Boolean, nullable=False, default=False, index=True)
    completed_at = Column(DateTime, nullable=True)
    archived_at = Column(DateTime, nullable=True)
    companionship_status = Column(String(20), nullable=True, index=True,
                                  comment="陪伴状态: observing / paused / completed")
    legacy_tracking_label = Column(String(80), nullable=True,
                                   comment="旧跟踪语义的用户可见兼容标签")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class TrackingEvent(Base):
    """Immutable user-visible lifecycle event for a tracking record."""
    __tablename__ = "tracking_events"
    __table_args__ = (UniqueConstraint("user_id", "tracking_id", "dedupe_key", name="uq_tracking_event_dedupe"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    tracking_id = Column(Integer, ForeignKey("tracking_records.id"), nullable=False, index=True)
    event_type = Column(String(40), nullable=False, index=True)
    event_time = Column(DateTime, nullable=False, server_default=func.now(), index=True)
    title = Column(String(160), nullable=False)
    description = Column(Text, nullable=True)
    metadata_json = Column(Text, nullable=True)
    dedupe_key = Column(String(160), nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class TrackingRiskAlert(Base):
    """Evidence-backed research risk alert; never a trading instruction."""
    __tablename__ = "tracking_risk_alerts"
    __table_args__ = (UniqueConstraint("user_id", "tracking_id", "dedupe_key", name="uq_tracking_risk_dedupe"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    tracking_id = Column(Integer, ForeignKey("tracking_records.id"), nullable=False, index=True)
    risk_type = Column(String(40), nullable=False, index=True)
    severity = Column(String(20), nullable=False, default="notice", index=True)
    status = Column(String(20), nullable=False, default="open", index=True)
    triggered_at = Column(DateTime, nullable=False, server_default=func.now())
    acknowledged_at = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    trigger_value = Column(Float, nullable=True)
    threshold_value = Column(Float, nullable=True)
    evidence_json = Column(Text, nullable=True)
    description = Column(Text, nullable=False)
    dedupe_key = Column(String(160), nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


class TrackingReviewTask(Base):
    """Idempotent review task created when a research horizon matures."""
    __tablename__ = "tracking_review_tasks"
    __table_args__ = (UniqueConstraint("user_id", "tracking_id", "horizon", name="uq_tracking_review_task_horizon"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    tracking_id = Column(Integer, ForeignKey("tracking_records.id"), nullable=False, index=True)
    horizon = Column(Integer, nullable=False)
    status = Column(String(20), nullable=False, default="pending", index=True)
    due_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


class TrackingReviewRecord(Base):
    """Persisted review conclusion, separate from task progress."""
    __tablename__ = "tracking_review_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    tracking_id = Column(Integer, ForeignKey("tracking_records.id"), nullable=False, index=True)
    task_id = Column(Integer, ForeignKey("tracking_review_tasks.id"), nullable=True, index=True)
    conclusion = Column(Text, nullable=False)
    outcome_assessment = Column(String(40), nullable=True)
    lessons = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
