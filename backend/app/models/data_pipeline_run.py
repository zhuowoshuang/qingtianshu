from sqlalchemy import Column, Date, DateTime, Integer, JSON, String, Text, func

from app.db.base import Base


class DataPipelineRun(Base):
    __tablename__ = "data_pipeline_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_key = Column(String(120), nullable=False, unique=True, index=True)
    expected_session = Column(Date, nullable=True, index=True)
    data_as_of = Column(Date, nullable=True)
    data_version = Column(String(160), nullable=True, index=True)
    status = Column(String(30), nullable=False, default="pending", index=True)
    current_stage = Column(String(50), nullable=True)
    request_id = Column(String(80), nullable=True, index=True)
    coverage_json = Column(JSON, nullable=True)
    next_retry_at = Column(DateTime, nullable=True, index=True)
    stage_started_at = Column(DateTime, nullable=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    result_json = Column(JSON, nullable=True)
    error_type = Column(String(80), nullable=True)
    error_detail = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
