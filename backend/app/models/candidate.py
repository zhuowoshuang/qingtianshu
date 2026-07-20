from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text, Index, func

from app.db.base import Base


class CandidateBatch(Base):
    __tablename__ = "candidate_batches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    research_date = Column(Date, nullable=False, index=True)
    generated_at = Column(DateTime, server_default=func.now(), nullable=False)
    data_as_of = Column(Date, nullable=True)
    batch_type = Column(String(40), nullable=False, default="daily_candidate")
    strategy_version = Column(String(80), nullable=False, default="multi_factor_rules_v1")
    portfolio_mode = Column(String(20), nullable=False, default="concentrated")
    status = Column(String(30), nullable=False, default="ready")
    reason = Column(Text, nullable=True)
    source_scope = Column(String(20), nullable=False, default="A_SHARE")
    environment_mode = Column(String(30), nullable=False, default="production")
    data_nature = Column(String(30), nullable=False, default="real_market")
    data_source_name = Column(String(100), nullable=True)
    candidate_count = Column(Integer, nullable=True)
    failure_reason = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=True)

    __table_args__ = (
        Index("idx_candidate_batch_date_mode", "research_date", "portfolio_mode"),
        Index(
            "uq_candidate_batch_identity",
            "research_date", "strategy_version", "portfolio_mode", "environment_mode", "data_nature",
            unique=True,
        ),
    )


class CandidateItem(Base):
    __tablename__ = "candidate_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    batch_id = Column(Integer, ForeignKey("candidate_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    rank = Column(Integer, nullable=False)
    sector = Column(String(100), nullable=True)
    role = Column(String(40), nullable=False, default="research_candidate")
    total_score = Column(Float, nullable=True)
    factor_breakdown = Column(JSON, nullable=True)
    positive_reasons = Column(JSON, nullable=True)
    risk_reasons = Column(JSON, nullable=True)
    avg_amount_20d = Column(Float, nullable=True)
    liquidity_percentile_20d = Column(Float, nullable=True)
    calculation_mode = Column(String(40), nullable=True)
    data_status = Column(String(30), nullable=False, default="available")
    detail_json = Column(JSON, nullable=True)
    invalidation_conditions = Column(JSON, nullable=True)
    source = Column(String(30), nullable=False, default="system_candidate")
    qualification_status = Column(String(30), nullable=False, default="qualified_candidate")
    stock_name = Column(String(100), nullable=True)
    data_as_of = Column(Date, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=True)

    __table_args__ = (Index("idx_candidate_item_batch_rank", "batch_id", "rank", unique=True),)


class HorizonScenario(Base):
    __tablename__ = "horizon_scenarios"

    id = Column(Integer, primary_key=True, autoincrement=True)
    candidate_item_id = Column(Integer, ForeignKey("candidate_items.id", ondelete="CASCADE"), nullable=False, index=True)
    horizon = Column(String(10), nullable=False)
    sample_size = Column(Integer, nullable=False, default=0)
    return_p20 = Column(Float, nullable=True)
    return_p50 = Column(Float, nullable=True)
    return_p80 = Column(Float, nullable=True)
    up_ratio = Column(Float, nullable=True)
    down_ratio = Column(Float, nullable=True)
    benchmark_outperform_ratio = Column(Float, nullable=True)
    industry_outperform_ratio = Column(Float, nullable=True)
    sample_start = Column(Date, nullable=True)
    sample_end = Column(Date, nullable=True)
    result_status = Column(String(30), nullable=False, default="sample_insufficient")
    scenario_status = Column(String(30), nullable=False, default="available")
    method_version = Column(String(40), nullable=False, default="historical_condition_v1")
    return_protocol_version = Column(String(20), nullable=False, default="legacy_v1")
    sample_protocol_version = Column(String(20), nullable=False, default="legacy_v1")
    entry_method = Column(String(40), nullable=True)
    comparable_to_v2 = Column(Boolean, nullable=False, default=False)
    sample_type = Column(String(50), nullable=True)
    symbol_scope = Column(String(30), nullable=True)
    condition_definition = Column(Text, nullable=True)
    raw_window_count = Column(Integer, nullable=True)
    valid_sample_count = Column(Integer, nullable=True)
    overlapping_sample_count = Column(Integer, nullable=True)
    independent_batch_count = Column(Integer, nullable=True)
    minimum_required = Column(Integer, nullable=True)
    maturity_status = Column(String(30), nullable=True)
    calculation_generated_at = Column(DateTime, nullable=True)
    benchmark_method = Column(String(60), nullable=True)
    benchmark_status = Column(String(30), nullable=True)
    industry_benchmark_status = Column(String(30), nullable=True)

    __table_args__ = (Index("idx_horizon_item_period", "candidate_item_id", "horizon", "return_protocol_version", unique=True),)


class RealizedOutcome(Base):
    __tablename__ = "realized_outcomes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    candidate_item_id = Column(Integer, ForeignKey("candidate_items.id", ondelete="CASCADE"), nullable=False, index=True)
    horizon = Column(String(10), nullable=False)
    entry_method = Column(String(30), nullable=False, default="T+1_open")
    entry_price = Column(Float, nullable=True)
    exit_price = Column(Float, nullable=True)
    actual_return = Column(Float, nullable=True)
    benchmark_return = Column(Float, nullable=True)
    industry_return = Column(Float, nullable=True)
    result_status = Column(String(30), nullable=False, default="pending")
    entry_date = Column(Date, nullable=True)
    exit_date = Column(Date, nullable=True)
    excess_return = Column(Float, nullable=True)
    calculated_at = Column(DateTime, nullable=True)
    target_date = Column(Date, nullable=True)
    data_as_of = Column(Date, nullable=True)
    unavailable_reason = Column(Text, nullable=True)
    return_protocol_version = Column(String(20), nullable=False, default="legacy_v1")
    sample_protocol_version = Column(String(20), nullable=False, default="legacy_v1")
    comparable_to_v2 = Column(Boolean, nullable=False, default=False)
    calculation_generated_at = Column(DateTime, nullable=True)
    benchmark_method = Column(String(60), nullable=True)
    benchmark_status = Column(String(30), nullable=True)
    industry_benchmark_status = Column(String(30), nullable=True)

    __table_args__ = (Index("idx_realized_item_period", "candidate_item_id", "horizon", "return_protocol_version", unique=True),)
