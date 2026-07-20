"""PAGE-02 source history and auditable research events."""
from alembic import op
import sqlalchemy as sa

revision = "9c0d1e2f3a4b"
down_revision = "8b9c0d1e2f3a"
branch_labels = None
depends_on = None

def upgrade():
    bind = op.get_bind(); inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("research_items")}
    for column in (sa.Column("strategy_version", sa.String(80)), sa.Column("signal_date", sa.Date()), sa.Column("target_open_date", sa.Date()), sa.Column("portfolio_mode", sa.String(20)), sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()), sa.Column("completed_at", sa.DateTime())):
        if column.name not in columns: op.add_column("research_items", column)
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("research_items")}
    if "idx_research_item_user_symbol_active" not in indexes: op.create_index("idx_research_item_user_symbol_active", "research_items", ["user_id", "symbol", "is_active"])
    if "research_item_source_events" not in inspector.get_table_names():
        op.create_table("research_item_source_events", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("research_item_id", sa.Integer(), sa.ForeignKey("research_items.id", ondelete="CASCADE"), nullable=False), sa.Column("source_type", sa.String(30), nullable=False), sa.Column("candidate_batch_id", sa.Integer(), sa.ForeignKey("candidate_batches.id")), sa.Column("candidate_item_id", sa.Integer(), sa.ForeignKey("candidate_items.id")), sa.Column("strategy_version", sa.String(80)), sa.Column("signal_date", sa.Date()), sa.Column("source_description", sa.Text()), sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()))
    if "ix_research_item_source_events_research_item_id" not in {i["name"] for i in sa.inspect(bind).get_indexes("research_item_source_events")}: op.create_index("ix_research_item_source_events_research_item_id", "research_item_source_events", ["research_item_id"])
    if "research_item_events" not in inspector.get_table_names():
        op.create_table("research_item_events", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("research_item_id", sa.Integer(), sa.ForeignKey("research_items.id", ondelete="CASCADE"), nullable=False), sa.Column("event_type", sa.String(40), nullable=False), sa.Column("before_status", sa.String(30)), sa.Column("after_status", sa.String(30)), sa.Column("description", sa.Text()), sa.Column("actor_type", sa.String(20), nullable=False, server_default="user"), sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()))
    if "ix_research_item_events_research_item_id" not in {i["name"] for i in sa.inspect(bind).get_indexes("research_item_events")}: op.create_index("ix_research_item_events_research_item_id", "research_item_events", ["research_item_id"])

def downgrade():
    op.drop_table("research_item_events"); op.drop_table("research_item_source_events")
    op.drop_index("idx_research_item_user_symbol_active", table_name="research_items")
    op.drop_column("research_items", "completed_at"); op.drop_column("research_items", "is_active"); op.drop_column("research_items", "portfolio_mode"); op.drop_column("research_items", "target_open_date"); op.drop_column("research_items", "signal_date"); op.drop_column("research_items", "strategy_version")
