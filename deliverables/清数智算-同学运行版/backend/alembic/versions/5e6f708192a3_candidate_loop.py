"""Persist daily candidate batches, historical scenarios and realized outcomes."""
from alembic import op
import sqlalchemy as sa

revision = "5e6f708192a3"
down_revision = "4d5e6f708192"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "candidate_batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("research_date", sa.Date(), nullable=False),
        sa.Column("generated_at", sa.DateTime(), nullable=False),
        sa.Column("data_as_of", sa.Date(), nullable=True),
        sa.Column("batch_type", sa.String(length=40), nullable=False),
        sa.Column("strategy_version", sa.String(length=80), nullable=False),
        sa.Column("portfolio_mode", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
    )
    op.create_index("idx_candidate_batch_date_mode", "candidate_batches", ["research_date", "portfolio_mode"])
    op.create_table(
        "candidate_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("batch_id", sa.Integer(), sa.ForeignKey("candidate_batches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("symbol", sa.String(length=20), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("sector", sa.String(length=100), nullable=True),
        sa.Column("role", sa.String(length=40), nullable=False),
        sa.Column("total_score", sa.Float(), nullable=True),
        sa.Column("factor_breakdown", sa.JSON(), nullable=True),
        sa.Column("positive_reasons", sa.JSON(), nullable=True),
        sa.Column("risk_reasons", sa.JSON(), nullable=True),
        sa.Column("avg_amount_20d", sa.Float(), nullable=True),
        sa.Column("liquidity_percentile_20d", sa.Float(), nullable=True),
        sa.Column("calculation_mode", sa.String(length=40), nullable=True),
        sa.Column("data_status", sa.String(length=30), nullable=False),
        sa.Column("detail_json", sa.JSON(), nullable=True),
    )
    op.create_index("idx_candidate_item_batch_rank", "candidate_items", ["batch_id", "rank"], unique=True)
    op.create_index("ix_candidate_items_batch_id", "candidate_items", ["batch_id"])
    op.create_index("ix_candidate_items_symbol", "candidate_items", ["symbol"])
    op.create_table(
        "horizon_scenarios",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("candidate_item_id", sa.Integer(), sa.ForeignKey("candidate_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("horizon", sa.String(length=10), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=False),
        sa.Column("return_p20", sa.Float(), nullable=True),
        sa.Column("return_p50", sa.Float(), nullable=True),
        sa.Column("return_p80", sa.Float(), nullable=True),
        sa.Column("up_ratio", sa.Float(), nullable=True),
        sa.Column("down_ratio", sa.Float(), nullable=True),
        sa.Column("benchmark_outperform_ratio", sa.Float(), nullable=True),
        sa.Column("industry_outperform_ratio", sa.Float(), nullable=True),
        sa.Column("sample_start", sa.Date(), nullable=True),
        sa.Column("sample_end", sa.Date(), nullable=True),
        sa.Column("result_status", sa.String(length=30), nullable=False),
    )
    op.create_index("idx_horizon_item_period", "horizon_scenarios", ["candidate_item_id", "horizon"], unique=True)
    op.create_index("ix_horizon_scenarios_candidate_item_id", "horizon_scenarios", ["candidate_item_id"])
    op.create_table(
        "realized_outcomes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("candidate_item_id", sa.Integer(), sa.ForeignKey("candidate_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("horizon", sa.String(length=10), nullable=False),
        sa.Column("entry_method", sa.String(length=30), nullable=False),
        sa.Column("entry_price", sa.Float(), nullable=True),
        sa.Column("exit_price", sa.Float(), nullable=True),
        sa.Column("actual_return", sa.Float(), nullable=True),
        sa.Column("benchmark_return", sa.Float(), nullable=True),
        sa.Column("industry_return", sa.Float(), nullable=True),
        sa.Column("result_status", sa.String(length=30), nullable=False),
    )
    op.create_index("idx_realized_item_period", "realized_outcomes", ["candidate_item_id", "horizon"], unique=True)
    op.create_index("ix_realized_outcomes_candidate_item_id", "realized_outcomes", ["candidate_item_id"])


def downgrade() -> None:
    op.drop_index("ix_realized_outcomes_candidate_item_id", table_name="realized_outcomes")
    op.drop_index("idx_realized_item_period", table_name="realized_outcomes")
    op.drop_table("realized_outcomes")
    op.drop_index("ix_horizon_scenarios_candidate_item_id", table_name="horizon_scenarios")
    op.drop_index("idx_horizon_item_period", table_name="horizon_scenarios")
    op.drop_table("horizon_scenarios")
    op.drop_index("ix_candidate_items_symbol", table_name="candidate_items")
    op.drop_index("ix_candidate_items_batch_id", table_name="candidate_items")
    op.drop_index("idx_candidate_item_batch_rank", table_name="candidate_items")
    op.drop_table("candidate_items")
    op.drop_index("idx_candidate_batch_date_mode", table_name="candidate_batches")
    op.drop_table("candidate_batches")
