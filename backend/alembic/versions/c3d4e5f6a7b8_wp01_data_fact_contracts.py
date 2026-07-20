"""WP-01 data fact, calendar and versioned return contracts."""
from alembic import op
import sqlalchemy as sa

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "a_share_universe_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("snapshot_date", sa.Date(), nullable=False),
        sa.Column("symbol", sa.String(20), nullable=False),
        sa.Column("stock_name", sa.String(100)),
        sa.Column("official_status", sa.String(30), nullable=False),
        sa.Column("security_type", sa.String(30), nullable=False),
        sa.Column("market", sa.String(20), nullable=False, server_default="A_SHARE"),
        sa.Column("exchange", sa.String(10)),
        sa.Column("listing_date", sa.Date()),
        sa.Column("cutoff_eligible", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("data_provider_symbol", sa.String(40)),
        sa.Column("mapping_status", sa.String(30), nullable=False, server_default="mapped"),
        sa.Column("source_name", sa.String(100), nullable=False),
        sa.Column("source_as_of", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("exclusion_reason", sa.String(160)),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("snapshot_date", "symbol", name="uq_a_share_universe_snapshot_symbol"),
    )
    op.create_index("ix_a_share_universe_snapshots_snapshot_date", "a_share_universe_snapshots", ["snapshot_date"])
    op.create_index("ix_a_share_universe_snapshots_symbol", "a_share_universe_snapshots", ["symbol"])
    op.create_index("ix_a_share_universe_snapshot_eligible", "a_share_universe_snapshots", ["snapshot_date", "cutoff_eligible"])
    op.create_table(
        "trading_calendar_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("market", sa.String(20), nullable=False, server_default="A_SHARE"),
        sa.Column("session_date", sa.Date(), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("session_status", sa.String(30), nullable=False, server_default="confirmed_open"),
        sa.Column("source_name", sa.String(100), nullable=False),
        sa.Column("source_as_of", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("market", "session_date", name="uq_trading_calendar_market_date"),
    )
    op.create_index("ix_trading_calendar_sessions_session_date", "trading_calendar_sessions", ["session_date"])
    op.create_index("ix_trading_calendar_open_date", "trading_calendar_sessions", ["market", "is_open", "session_date"])

    with op.batch_alter_table("horizon_scenarios") as batch:
        batch.drop_index("idx_horizon_item_period")
        batch.add_column(sa.Column("return_protocol_version", sa.String(20), nullable=False, server_default="legacy_v1"))
        batch.add_column(sa.Column("sample_protocol_version", sa.String(20), nullable=False, server_default="legacy_v1"))
        batch.add_column(sa.Column("entry_method", sa.String(40)))
        batch.add_column(sa.Column("comparable_to_v2", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("sample_type", sa.String(50)))
        batch.add_column(sa.Column("symbol_scope", sa.String(30)))
        batch.add_column(sa.Column("condition_definition", sa.Text()))
        batch.add_column(sa.Column("raw_window_count", sa.Integer()))
        batch.add_column(sa.Column("valid_sample_count", sa.Integer()))
        batch.add_column(sa.Column("overlapping_sample_count", sa.Integer()))
        batch.add_column(sa.Column("independent_batch_count", sa.Integer()))
        batch.add_column(sa.Column("minimum_required", sa.Integer()))
        batch.add_column(sa.Column("maturity_status", sa.String(30)))
        batch.add_column(sa.Column("calculation_generated_at", sa.DateTime()))
        batch.add_column(sa.Column("benchmark_method", sa.String(60)))
        batch.add_column(sa.Column("benchmark_status", sa.String(30)))
        batch.add_column(sa.Column("industry_benchmark_status", sa.String(30)))
        batch.create_index("idx_horizon_item_period", ["candidate_item_id", "horizon", "return_protocol_version"], unique=True)

    with op.batch_alter_table("realized_outcomes") as batch:
        batch.drop_index("idx_realized_item_period")
        batch.add_column(sa.Column("target_date", sa.Date()))
        batch.add_column(sa.Column("data_as_of", sa.Date()))
        batch.add_column(sa.Column("unavailable_reason", sa.Text()))
        batch.add_column(sa.Column("return_protocol_version", sa.String(20), nullable=False, server_default="legacy_v1"))
        batch.add_column(sa.Column("sample_protocol_version", sa.String(20), nullable=False, server_default="legacy_v1"))
        batch.add_column(sa.Column("comparable_to_v2", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("calculation_generated_at", sa.DateTime()))
        batch.add_column(sa.Column("benchmark_method", sa.String(60)))
        batch.add_column(sa.Column("benchmark_status", sa.String(30)))
        batch.add_column(sa.Column("industry_benchmark_status", sa.String(30)))
        batch.create_index("idx_realized_item_period", ["candidate_item_id", "horizon", "return_protocol_version"], unique=True)


def downgrade() -> None:
    # V2 rows are derived and reproducible. They cannot coexist under the
    # legacy (candidate_item_id, horizon) uniqueness contract, so remove only
    # those new-version rows before restoring the old schema. Legacy rows and
    # immutable report snapshots remain untouched.
    op.execute("DELETE FROM realized_outcomes WHERE return_protocol_version = 'v2'")
    op.execute("DELETE FROM horizon_scenarios WHERE return_protocol_version = 'v2'")
    with op.batch_alter_table("realized_outcomes") as batch:
        batch.drop_index("idx_realized_item_period")
        for name in ("industry_benchmark_status", "benchmark_status", "benchmark_method", "calculation_generated_at", "comparable_to_v2", "sample_protocol_version", "return_protocol_version", "unavailable_reason", "data_as_of", "target_date"):
            batch.drop_column(name)
        batch.create_index("idx_realized_item_period", ["candidate_item_id", "horizon"], unique=True)
    with op.batch_alter_table("horizon_scenarios") as batch:
        batch.drop_index("idx_horizon_item_period")
        for name in ("industry_benchmark_status", "benchmark_status", "benchmark_method", "calculation_generated_at", "maturity_status", "minimum_required", "independent_batch_count", "overlapping_sample_count", "valid_sample_count", "raw_window_count", "condition_definition", "symbol_scope", "sample_type", "comparable_to_v2", "entry_method", "sample_protocol_version", "return_protocol_version"):
            batch.drop_column(name)
        batch.create_index("idx_horizon_item_period", ["candidate_item_id", "horizon"], unique=True)
    op.drop_table("trading_calendar_sessions")
    op.drop_table("a_share_universe_snapshots")
