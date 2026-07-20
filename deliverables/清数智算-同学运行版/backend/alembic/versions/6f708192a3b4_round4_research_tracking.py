"""Round 4: research list, tracking records, extended candidate fields.

Revision ID: 6f708192a3b4
Revises: 5e6f708192a3
Create Date: 2026-07-14
"""
from alembic import op
import sqlalchemy as sa

revision = "6f708192a3b4"
down_revision = "5e6f708192a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── research_items ──
    op.create_table(
        "research_items",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("symbol", sa.String(length=20), nullable=False),
        sa.Column("stock_name", sa.String(length=100), nullable=True),
        sa.Column("source_type", sa.String(length=30), nullable=False, server_default="user_added"),
        sa.Column("candidate_batch_id", sa.Integer(), sa.ForeignKey("candidate_batches.id"), nullable=True),
        sa.Column("candidate_item_id", sa.Integer(), sa.ForeignKey("candidate_items.id"), nullable=True),
        sa.Column("added_reason", sa.Text(), nullable=True),
        sa.Column("research_status", sa.String(length=30), nullable=False, server_default="observe"),
        sa.Column("planned_horizon", sa.String(length=10), nullable=True),
        sa.Column("user_note", sa.Text(), nullable=True),
        sa.Column("added_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_research_items_user_id", "research_items", ["user_id"])
    op.create_index("ix_research_items_symbol", "research_items", ["symbol"])
    op.create_index("ix_research_items_source_type", "research_items", ["source_type"])

    # ── tracking_records ──
    op.create_table(
        "tracking_records",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("research_item_id", sa.Integer(), sa.ForeignKey("research_items.id"), nullable=True),
        sa.Column("candidate_batch_id", sa.Integer(), sa.ForeignKey("candidate_batches.id"), nullable=True),
        sa.Column("candidate_item_id", sa.Integer(), sa.ForeignKey("candidate_items.id"), nullable=True),
        sa.Column("symbol", sa.String(length=20), nullable=False),
        sa.Column("stock_name", sa.String(length=100), nullable=True),
        sa.Column("tracking_type", sa.String(length=30), nullable=False, server_default="watch"),
        sa.Column("planned_entry_condition", sa.Text(), nullable=True),
        sa.Column("actual_entry_price", sa.Float(), nullable=True),
        sa.Column("actual_entry_date", sa.Date(), nullable=True),
        sa.Column("simulated_quantity", sa.Integer(), nullable=True),
        sa.Column("planned_exit_condition", sa.Text(), nullable=True),
        sa.Column("review_status", sa.String(length=30), nullable=False, server_default="tracking"),
        sa.Column("review_conclusion", sa.Text(), nullable=True),
        sa.Column("t3_outcome_status", sa.String(length=30), nullable=True),
        sa.Column("t5_outcome_status", sa.String(length=30), nullable=True),
        sa.Column("t10_outcome_status", sa.String(length=30), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index("ix_tracking_records_user_id", "tracking_records", ["user_id"])
    op.create_index("ix_tracking_records_symbol", "tracking_records", ["symbol"])
    op.create_index("ix_tracking_records_review_status", "tracking_records", ["review_status"])

    # ── extended candidate_batches columns ──
    for col, ddl in [
        ("source_scope", "source_scope VARCHAR(20) DEFAULT 'A_SHARE'"),
        ("candidate_count", "candidate_count INTEGER"),
        ("failure_reason", "failure_reason TEXT"),
    ]:
        op.execute(f"ALTER TABLE candidate_batches ADD COLUMN {ddl}")

    # ── extended candidate_items columns ──
    for col, ddl in [
        ("invalidation_conditions", "invalidation_conditions JSON"),
        ("source", "source VARCHAR(30) DEFAULT 'system_candidate'"),
    ]:
        op.execute(f"ALTER TABLE candidate_items ADD COLUMN {ddl}")

    # ── extended horizon_scenarios columns ──
    for col, ddl in [
        ("scenario_status", "scenario_status VARCHAR(30) DEFAULT 'available'"),
        ("method_version", "method_version VARCHAR(40) DEFAULT 'historical_condition_v1'"),
    ]:
        op.execute(f"ALTER TABLE horizon_scenarios ADD COLUMN {ddl}")

    # ── extended realized_outcomes columns ──
    for col, ddl in [
        ("entry_date", "entry_date DATE"),
        ("exit_date", "exit_date DATE"),
        ("excess_return", "excess_return FLOAT"),
        ("calculated_at", "calculated_at DATETIME"),
    ]:
        op.execute(f"ALTER TABLE realized_outcomes ADD COLUMN {ddl}")


def downgrade() -> None:
    # ── remove extended realized_outcomes columns ──
    for col in ["entry_date", "exit_date", "excess_return", "calculated_at"]:
        op.execute(f"ALTER TABLE realized_outcomes DROP COLUMN {col}")

    # ── remove extended horizon_scenarios columns ──
    for col in ["scenario_status", "method_version"]:
        op.execute(f"ALTER TABLE horizon_scenarios DROP COLUMN {col}")

    # ── remove extended candidate_items columns ──
    for col in ["invalidation_conditions", "source"]:
        op.execute(f"ALTER TABLE candidate_items DROP COLUMN {col}")

    # ── remove extended candidate_batches columns ──
    for col in ["source_scope", "candidate_count", "failure_reason"]:
        op.execute(f"ALTER TABLE candidate_batches DROP COLUMN {col}")

    # ── drop tracking_records ──
    op.drop_index("ix_tracking_records_user_id", table_name="tracking_records")
    op.drop_index("ix_tracking_records_symbol", table_name="tracking_records")
    op.drop_index("ix_tracking_records_review_status", table_name="tracking_records")
    op.drop_table("tracking_records")

    # ── drop research_items ──
    op.drop_index("ix_research_items_user_id", table_name="research_items")
    op.drop_index("ix_research_items_symbol", table_name="research_items")
    op.drop_index("ix_research_items_source_type", table_name="research_items")
    op.drop_table("research_items")
