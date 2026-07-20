from sqlalchemy import Column, Date, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func

from app.db.base import Base


class DataResourceVersion(Base):
    """Persistent cache/event version for one public or user-owned resource."""

    __tablename__ = "data_resource_versions"
    __table_args__ = (
        UniqueConstraint("resource_name", "owner_key", name="uq_data_resource_version_scope"),
        Index("ix_data_resource_versions_resource_version", "resource_name", "version"),
        Index("ix_data_resource_versions_user_id", "user_id"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    resource_name = Column(String(80), nullable=False)
    owner_key = Column(String(100), nullable=False, default="public")
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    version = Column(Integer, nullable=False, default=1)
    data_as_of = Column(Date, nullable=True)
    pipeline_run_id = Column(Integer, ForeignKey("data_pipeline_runs.id"), nullable=True)
    payload_digest = Column(String(128), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
