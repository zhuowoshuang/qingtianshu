"""AI 决策陪伴、用户记忆与复盘领域模型。"""

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func

from app.db.base import Base


class Conversation(Base):
    __tablename__ = "conversations"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(160), nullable=False, default="新的研究对话")
    symbol = Column(String(20), nullable=True, index=True)
    stock_name = Column(String(100), nullable=True)
    review_task_id = Column(Integer, nullable=True, index=True)
    status = Column(String(20), nullable=False, default="active", index=True)
    last_message_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    __table_args__ = (Index("ix_conversations_user_status_updated", "user_id", "status", "updated_at"),)


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    role = Column(String(20), nullable=False)
    content = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="completed", index=True)
    model_name = Column(String(120), nullable=True)
    prompt_version = Column(String(40), nullable=True)
    context_ids_json = Column(Text, nullable=True)
    tool_calls_json = Column(Text, nullable=True)
    data_as_of = Column(DateTime, nullable=True)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    truncated = Column(Boolean, nullable=False, default=False)
    error_type = Column(String(80), nullable=True)
    request_id = Column(String(80), nullable=True, index=True)
    idempotency_key = Column(String(160), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now(), index=True)
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_conversation_message_idempotency"),
        Index("ix_conversation_messages_conversation_created", "conversation_id", "created_at"),
    )


class MemoryEntry(Base):
    __tablename__ = "memory_entries"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    memory_level = Column(String(20), nullable=False, index=True, comment="quick / deep")
    status = Column(String(20), nullable=False, default="draft", index=True)
    symbol = Column(String(20), nullable=True, index=True)
    stock_name = Column(String(100), nullable=True)
    research_item_id = Column(Integer, ForeignKey("research_items.id"), nullable=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True, index=True)
    source_type = Column(String(30), nullable=False, default="user_input", index=True)
    original_text = Column(Text, nullable=False)
    ai_summary = Column(Text, nullable=True)
    ai_observation = Column(Text, nullable=True)
    emotional_state = Column(String(80), nullable=True)
    self_reported_position = Column(String(120), nullable=True)
    expectation = Column(Text, nullable=True)
    main_concern = Column(Text, nullable=True)
    validation_question = Column(Text, nullable=True)
    next_review_date = Column(Date, nullable=True, index=True)
    user_confirmed = Column(Boolean, nullable=False, default=False, index=True)
    occurred_on = Column(Date, nullable=True, index=True)
    data_as_of = Column(DateTime, nullable=True)
    source_snapshot_json = Column(Text, nullable=True)
    method_version = Column(String(40), nullable=False, default="memory_v1")
    legacy_key = Column(String(120), nullable=True, unique=True, index=True)
    deleted_at = Column(DateTime, nullable=True, index=True)
    confirmed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now(), index=True)
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    __table_args__ = (Index("ix_memory_entries_user_symbol_created", "user_id", "symbol", "created_at"),)


class ReflectionSession(Base):
    __tablename__ = "reflection_sessions"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    symbol = Column(String(20), nullable=True, index=True)
    stock_name = Column(String(100), nullable=True)
    research_item_id = Column(Integer, ForeignKey("research_items.id"), nullable=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True, index=True)
    source_memory_id = Column(Integer, ForeignKey("memory_entries.id"), nullable=True, index=True)
    review_task_id = Column(Integer, nullable=True, index=True)
    status = Column(String(20), nullable=False, default="draft", index=True)
    review_type = Column(String(30), nullable=False, default="decision_review")
    original_text = Column(Text, nullable=False)
    decision_context = Column(Text, nullable=True)
    outcome_text = Column(Text, nullable=True)
    ai_summary = Column(Text, nullable=True)
    ai_observation = Column(Text, nullable=True)
    market_snapshot_json = Column(Text, nullable=True)
    data_as_of = Column(Date, nullable=True)
    judgment_change = Column(Text, nullable=True)
    feeling_change = Column(Text, nullable=True)
    user_conclusion = Column(Text, nullable=True)
    future_reminder = Column(Text, nullable=True)
    user_confirmed = Column(Boolean, nullable=False, default=False)
    planned_review_date = Column(Date, nullable=True, index=True)
    confirmed_at = Column(DateTime, nullable=True)
    deleted_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now(), index=True)
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


class UserConfirmedPattern(Base):
    __tablename__ = "user_confirmed_patterns"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    symbol = Column(String(20), nullable=True, index=True)
    pattern_type = Column(String(30), nullable=False, default="decision_habit", index=True)
    status = Column(String(20), nullable=False, default="draft", index=True)
    original_text = Column(Text, nullable=False)
    ai_summary = Column(Text, nullable=True)
    evidence_memory_ids_json = Column(Text, nullable=True)
    evidence_reflection_ids_json = Column(Text, nullable=True)
    use_in_future_context = Column(Boolean, nullable=False, default=True)
    user_confirmed = Column(Boolean, nullable=False, default=False)
    confirmed_at = Column(DateTime, nullable=True)
    disabled_at = Column(DateTime, nullable=True)
    deleted_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


class DailyContextSnapshot(Base):
    __tablename__ = "daily_context_snapshots"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    snapshot_date = Column(Date, nullable=False, index=True)
    market = Column(String(20), nullable=False, default="A股")
    data_as_of = Column(DateTime, nullable=True)
    context_json = Column(Text, nullable=False)
    source_versions_json = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    __table_args__ = (UniqueConstraint("user_id", "snapshot_date", name="uq_daily_context_user_date"),)


class MemoryReport(Base):
    __tablename__ = "memory_reports"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    report_type = Column(String(30), nullable=False, default="memory_review", index=True)
    title = Column(String(200), nullable=False)
    status = Column(String(20), nullable=False, default="draft", index=True)
    period_start = Column(Date, nullable=True)
    period_end = Column(Date, nullable=True)
    content_json = Column(Text, nullable=False)
    source_memory_ids_json = Column(Text, nullable=True)
    source_reflection_ids_json = Column(Text, nullable=True)
    source_pattern_ids_json = Column(Text, nullable=True)
    model_name = Column(String(120), nullable=True)
    prompt_version = Column(String(40), nullable=True)
    idempotency_key = Column(String(160), nullable=True)
    deleted_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now(), index=True)
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key", name="uq_memory_report_idempotency"),)


class MemoryReviewTask(Base):
    __tablename__ = "memory_review_tasks"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    symbol = Column(String(20), nullable=True, index=True)
    stock_name = Column(String(100), nullable=True)
    source_memory_id = Column(Integer, ForeignKey("memory_entries.id"), nullable=True, index=True)
    source_reflection_id = Column(Integer, ForeignKey("reflection_sessions.id"), nullable=True, index=True)
    task_type = Column(String(30), nullable=False, index=True)
    due_at = Column(DateTime, nullable=True, index=True)
    trigger_reason = Column(Text, nullable=False)
    ai_suggested = Column(Boolean, nullable=False, default=False)
    status = Column(String(20), nullable=False, default="pending", index=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    archived_at = Column(DateTime, nullable=True, index=True)
    __table_args__ = (Index("ix_memory_review_tasks_user_status_due", "user_id", "status", "due_at"),)


class WeeklyReflection(Base):
    __tablename__ = "weekly_reflections"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    period_start = Column(Date, nullable=False, index=True)
    period_end = Column(Date, nullable=False, index=True)
    data_as_of = Column(Date, nullable=True)
    draft_json = Column(Text, nullable=False)
    confirmed_json = Column(Text, nullable=True)
    source_memory_ids_json = Column(Text, nullable=True)
    source_reflection_ids_json = Column(Text, nullable=True)
    ai_provider = Column(String(120), nullable=True)
    ai_model = Column(String(120), nullable=True)
    status = Column(String(20), nullable=False, default="draft", index=True)
    user_confirmed = Column(Boolean, nullable=False, default=False)
    generated_at = Column(DateTime, nullable=False, server_default=func.now())
    confirmed_at = Column(DateTime, nullable=True)
    archived_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("user_id", "period_start", "period_end", "status", name="uq_weekly_reflection_user_period_status"),
        Index("ix_weekly_reflections_user_period", "user_id", "period_start", "period_end"),
    )
