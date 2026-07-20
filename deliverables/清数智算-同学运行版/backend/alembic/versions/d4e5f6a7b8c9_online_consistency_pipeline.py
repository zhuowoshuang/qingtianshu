"""online consistency and data pipeline contracts

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
"""
from alembic import op
import sqlalchemy as sa


revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()

    def columns(table: str) -> set[str]:
        return {item["name"] for item in sa.inspect(bind).get_columns(table)}

    def indexes(table: str) -> set[str]:
        return {item["name"] for item in sa.inspect(bind).get_indexes(table)}

    if "uq_candidate_batch_identity" not in indexes("candidate_batches"):
        op.create_index(
            "uq_candidate_batch_identity", "candidate_batches",
            ["research_date", "strategy_version", "portfolio_mode", "environment_mode", "data_nature"],
            unique=True,
        )
    if "uq_research_item_active_user_symbol" not in indexes("research_items"):
        op.create_index(
            "uq_research_item_active_user_symbol", "research_items", ["user_id", "symbol"], unique=True,
            sqlite_where=sa.text("is_active = 1"), postgresql_where=sa.text("is_active IS TRUE"),
        )
    tracking_columns = columns("tracking_records")
    tracking_indexes = indexes("tracking_records")
    if "active_dedupe_key" not in tracking_columns or "ix_tracking_records_active_dedupe_key" not in tracking_indexes:
        with op.batch_alter_table("tracking_records") as batch:
            if "active_dedupe_key" not in tracking_columns:
                batch.add_column(sa.Column("active_dedupe_key", sa.String(180), nullable=True))
            if "ix_tracking_records_active_dedupe_key" not in tracking_indexes:
                batch.create_index("ix_tracking_records_active_dedupe_key", ["active_dedupe_key"], unique=True)
    op.execute("""
        UPDATE tracking_records
        SET active_dedupe_key = CAST(user_id AS VARCHAR) || ':' ||
            COALESCE(CAST(candidate_batch_id AS VARCHAR), '-') || ':' ||
            COALESCE(CAST(candidate_item_id AS VARCHAR), '-') || ':' || symbol || ':' || tracking_type
        WHERE lifecycle_status <> 'archived'
    """)
    report_columns = columns("reports")
    if not {"candidate_batch_id", "candidate_item_id", "idempotency_key"}.issubset(report_columns):
        with op.batch_alter_table("reports") as batch:
            if "candidate_batch_id" not in report_columns:
                batch.add_column(sa.Column("candidate_batch_id", sa.Integer(), nullable=True))
            if "candidate_item_id" not in report_columns:
                batch.add_column(sa.Column("candidate_item_id", sa.Integer(), nullable=True))
            if "idempotency_key" not in report_columns:
                batch.add_column(sa.Column("idempotency_key", sa.String(180), nullable=True))
            batch.create_foreign_key("fk_reports_candidate_batch", "candidate_batches", ["candidate_batch_id"], ["id"])
            batch.create_foreign_key("fk_reports_candidate_item", "candidate_items", ["candidate_item_id"], ["id"])
            batch.create_index("ix_reports_candidate_batch_id", ["candidate_batch_id"])
            batch.create_index("ix_reports_candidate_item_id", ["candidate_item_id"])
            batch.create_index("ix_reports_idempotency_key", ["idempotency_key"], unique=True)
    if bind.dialect.name == "sqlite":
        op.execute("""
            UPDATE reports SET
                candidate_batch_id = COALESCE(candidate_batch_id, json_extract(content_json, '$.candidate_batch_id'), json_extract(content_json, '$.batch_id')),
                candidate_item_id = COALESCE(candidate_item_id, json_extract(content_json, '$.candidate_item_id'))
            WHERE content_json IS NOT NULL
        """)
    elif bind.dialect.name == "postgresql":
        op.execute("""
            UPDATE reports SET
                candidate_batch_id = COALESCE(candidate_batch_id, NULLIF(content_json->>'candidate_batch_id','')::integer, NULLIF(content_json->>'batch_id','')::integer),
                candidate_item_id = COALESCE(candidate_item_id, NULLIF(content_json->>'candidate_item_id','')::integer)
            WHERE content_json IS NOT NULL
        """)
    if not sa.inspect(bind).has_table("data_pipeline_runs"):
        op.create_table(
            "data_pipeline_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_key", sa.String(120), nullable=False),
        sa.Column("expected_session", sa.Date()),
        sa.Column("data_as_of", sa.Date()),
        sa.Column("data_version", sa.String(160)),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("current_stage", sa.String(50)),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("result_json", sa.JSON()),
        sa.Column("error_type", sa.String(80)),
        sa.Column("error_detail", sa.Text()),
        sa.Column("started_at", sa.DateTime()),
        sa.Column("finished_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("run_key", name="uq_data_pipeline_run_key"),
        )
    pipeline_indexes = indexes("data_pipeline_runs")
    for name, fields in (
        ("ix_data_pipeline_runs_run_key", ["run_key"]),
        ("ix_data_pipeline_runs_expected_session", ["expected_session"]),
        ("ix_data_pipeline_runs_data_version", ["data_version"]),
        ("ix_data_pipeline_runs_status", ["status"]),
    ):
        if name not in pipeline_indexes:
            op.create_index(name, "data_pipeline_runs", fields, unique=name == "ix_data_pipeline_runs_run_key")


def downgrade() -> None:
    op.drop_table("data_pipeline_runs")
    with op.batch_alter_table("reports") as batch:
        batch.drop_index("ix_reports_idempotency_key")
        batch.drop_index("ix_reports_candidate_item_id")
        batch.drop_index("ix_reports_candidate_batch_id")
        batch.drop_constraint("fk_reports_candidate_item", type_="foreignkey")
        batch.drop_constraint("fk_reports_candidate_batch", type_="foreignkey")
        batch.drop_column("idempotency_key")
        batch.drop_column("candidate_item_id")
        batch.drop_column("candidate_batch_id")
    with op.batch_alter_table("tracking_records") as batch:
        batch.drop_index("ix_tracking_records_active_dedupe_key")
        batch.drop_column("active_dedupe_key")
    op.drop_index("uq_research_item_active_user_symbol", table_name="research_items")
    op.drop_index("uq_candidate_batch_identity", table_name="candidate_batches")
