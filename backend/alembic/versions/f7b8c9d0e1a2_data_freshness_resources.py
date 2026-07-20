"""Persistent data freshness resources and pipeline diagnostics.

Revision ID: f7b8c9d0e1a2
Revises: f6a7b8c9d0e1
"""
from alembic import op
import sqlalchemy as sa


revision = "f7b8c9d0e1a2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "data_resource_versions" not in tables:
        op.create_table(
            "data_resource_versions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("resource_name", sa.String(80), nullable=False),
            sa.Column("owner_key", sa.String(100), nullable=False, server_default="public"),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("data_as_of", sa.Date(), nullable=True),
            sa.Column("pipeline_run_id", sa.Integer(), sa.ForeignKey("data_pipeline_runs.id"), nullable=True),
            sa.Column("payload_digest", sa.String(128), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("resource_name", "owner_key", name="uq_data_resource_version_scope"),
        )
        op.create_index(
            "ix_data_resource_versions_resource_version",
            "data_resource_versions",
            ["resource_name", "version"],
        )
        op.create_index("ix_data_resource_versions_user_id", "data_resource_versions", ["user_id"])

    pipeline_columns = {item["name"] for item in sa.inspect(bind).get_columns("data_pipeline_runs")}
    pipeline_indexes = {item["name"] for item in sa.inspect(bind).get_indexes("data_pipeline_runs")}
    with op.batch_alter_table("data_pipeline_runs") as batch:
        if "request_id" not in pipeline_columns:
            batch.add_column(sa.Column("request_id", sa.String(80), nullable=True))
        if "coverage_json" not in pipeline_columns:
            batch.add_column(sa.Column("coverage_json", sa.JSON(), nullable=True))
        if "next_retry_at" not in pipeline_columns:
            batch.add_column(sa.Column("next_retry_at", sa.DateTime(), nullable=True))
        if "stage_started_at" not in pipeline_columns:
            batch.add_column(sa.Column("stage_started_at", sa.DateTime(), nullable=True))
        if "ix_data_pipeline_runs_request_id" not in pipeline_indexes:
            batch.create_index("ix_data_pipeline_runs_request_id", ["request_id"])
        if "ix_data_pipeline_runs_next_retry_at" not in pipeline_indexes:
            batch.create_index("ix_data_pipeline_runs_next_retry_at", ["next_retry_at"])


def downgrade() -> None:
    with op.batch_alter_table("data_pipeline_runs") as batch:
        batch.drop_index("ix_data_pipeline_runs_next_retry_at")
        batch.drop_index("ix_data_pipeline_runs_request_id")
        batch.drop_column("stage_started_at")
        batch.drop_column("next_retry_at")
        batch.drop_column("coverage_json")
        batch.drop_column("request_id")
    op.drop_index("ix_data_resource_versions_user_id", table_name="data_resource_versions")
    op.drop_index("ix_data_resource_versions_resource_version", table_name="data_resource_versions")
    op.drop_table("data_resource_versions")
