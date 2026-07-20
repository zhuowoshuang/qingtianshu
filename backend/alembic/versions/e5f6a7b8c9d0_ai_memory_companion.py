"""AI decision companion and user memory foundation.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
"""
from alembic import op
import sqlalchemy as sa


revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "conversations" not in tables:
        op.create_table("conversations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("title", sa.String(160), nullable=False),
            sa.Column("symbol", sa.String(20)), sa.Column("stock_name", sa.String(100)),
            sa.Column("status", sa.String(20), nullable=False, server_default="active"),
            sa.Column("last_message_at", sa.DateTime()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_conversations_user_id", "conversations", ["user_id"])
        op.create_index("ix_conversations_symbol", "conversations", ["symbol"])
        op.create_index("ix_conversations_status", "conversations", ["status"])
        op.create_index("ix_conversations_last_message_at", "conversations", ["last_message_at"])
        op.create_index("ix_conversations_user_status_updated", "conversations", ["user_id", "status", "updated_at"])

    if "conversation_messages" not in tables:
        op.create_table("conversation_messages",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("conversation_id", sa.Integer(), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("role", sa.String(20), nullable=False), sa.Column("content", sa.Text(), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="completed"),
            sa.Column("model_name", sa.String(120)), sa.Column("prompt_version", sa.String(40)),
            sa.Column("context_ids_json", sa.Text()), sa.Column("tool_calls_json", sa.Text()),
            sa.Column("data_as_of", sa.DateTime()), sa.Column("input_tokens", sa.Integer()),
            sa.Column("output_tokens", sa.Integer()), sa.Column("truncated", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("error_type", sa.String(80)), sa.Column("request_id", sa.String(80)),
            sa.Column("idempotency_key", sa.String(160)),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "idempotency_key", name="uq_conversation_message_idempotency"),
        )
        for name, cols in (("ix_conversation_messages_conversation_id", ["conversation_id"]), ("ix_conversation_messages_user_id", ["user_id"]), ("ix_conversation_messages_status", ["status"]), ("ix_conversation_messages_request_id", ["request_id"]), ("ix_conversation_messages_created_at", ["created_at"]), ("ix_conversation_messages_conversation_created", ["conversation_id", "created_at"])):
            op.create_index(name, "conversation_messages", cols)

    if "memory_entries" not in tables:
        op.create_table("memory_entries",
            sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("memory_level", sa.String(20), nullable=False), sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
            sa.Column("symbol", sa.String(20)), sa.Column("stock_name", sa.String(100)),
            sa.Column("research_item_id", sa.Integer(), sa.ForeignKey("research_items.id")), sa.Column("conversation_id", sa.Integer(), sa.ForeignKey("conversations.id")),
            sa.Column("source_type", sa.String(30), nullable=False, server_default="user_input"),
            sa.Column("original_text", sa.Text(), nullable=False), sa.Column("ai_summary", sa.Text()), sa.Column("ai_observation", sa.Text()),
            sa.Column("user_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()), sa.Column("occurred_on", sa.Date()),
            sa.Column("data_as_of", sa.DateTime()), sa.Column("source_snapshot_json", sa.Text()),
            sa.Column("method_version", sa.String(40), nullable=False, server_default="memory_v1"),
            sa.Column("legacy_key", sa.String(120)), sa.Column("deleted_at", sa.DateTime()), sa.Column("confirmed_at", sa.DateTime()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("legacy_key", name="uq_memory_entries_legacy_key"),
        )
        for name, cols in (("ix_memory_entries_user_id", ["user_id"]), ("ix_memory_entries_memory_level", ["memory_level"]), ("ix_memory_entries_status", ["status"]), ("ix_memory_entries_symbol", ["symbol"]), ("ix_memory_entries_research_item_id", ["research_item_id"]), ("ix_memory_entries_conversation_id", ["conversation_id"]), ("ix_memory_entries_source_type", ["source_type"]), ("ix_memory_entries_user_confirmed", ["user_confirmed"]), ("ix_memory_entries_occurred_on", ["occurred_on"]), ("ix_memory_entries_legacy_key", ["legacy_key"]), ("ix_memory_entries_deleted_at", ["deleted_at"]), ("ix_memory_entries_created_at", ["created_at"]), ("ix_memory_entries_user_symbol_created", ["user_id", "symbol", "created_at"])):
            op.create_index(name, "memory_entries", cols, unique=name == "ix_memory_entries_legacy_key")

    if "reflection_sessions" not in tables:
        op.create_table("reflection_sessions",
            sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("symbol", sa.String(20)), sa.Column("stock_name", sa.String(100)),
            sa.Column("research_item_id", sa.Integer(), sa.ForeignKey("research_items.id")), sa.Column("conversation_id", sa.Integer(), sa.ForeignKey("conversations.id")),
            sa.Column("status", sa.String(20), nullable=False, server_default="draft"), sa.Column("review_type", sa.String(30), nullable=False, server_default="decision_review"),
            sa.Column("original_text", sa.Text(), nullable=False), sa.Column("decision_context", sa.Text()), sa.Column("outcome_text", sa.Text()),
            sa.Column("ai_summary", sa.Text()), sa.Column("ai_observation", sa.Text()), sa.Column("user_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("planned_review_date", sa.Date()), sa.Column("confirmed_at", sa.DateTime()), sa.Column("deleted_at", sa.DateTime()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        for col in ("user_id", "symbol", "research_item_id", "conversation_id", "status", "planned_review_date", "deleted_at", "created_at"):
            op.create_index(f"ix_reflection_sessions_{col}", "reflection_sessions", [col])

    if "user_confirmed_patterns" not in tables:
        op.create_table("user_confirmed_patterns",
            sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("symbol", sa.String(20)), sa.Column("pattern_type", sa.String(30), nullable=False, server_default="decision_habit"),
            sa.Column("status", sa.String(20), nullable=False, server_default="draft"), sa.Column("original_text", sa.Text(), nullable=False),
            sa.Column("ai_summary", sa.Text()), sa.Column("evidence_memory_ids_json", sa.Text()), sa.Column("user_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("confirmed_at", sa.DateTime()), sa.Column("deleted_at", sa.DateTime()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        for col in ("user_id", "symbol", "pattern_type", "status", "deleted_at"):
            op.create_index(f"ix_user_confirmed_patterns_{col}", "user_confirmed_patterns", [col])

    if "daily_context_snapshots" not in tables:
        op.create_table("daily_context_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("snapshot_date", sa.Date(), nullable=False), sa.Column("market", sa.String(20), nullable=False, server_default="A股"),
            sa.Column("data_as_of", sa.DateTime()), sa.Column("context_json", sa.Text(), nullable=False), sa.Column("source_versions_json", sa.Text()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "snapshot_date", name="uq_daily_context_user_date"),
        )
        op.create_index("ix_daily_context_snapshots_user_id", "daily_context_snapshots", ["user_id"])
        op.create_index("ix_daily_context_snapshots_snapshot_date", "daily_context_snapshots", ["snapshot_date"])

    if "memory_reports" not in tables:
        op.create_table("memory_reports",
            sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("report_type", sa.String(30), nullable=False, server_default="memory_review"), sa.Column("title", sa.String(200), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="draft"), sa.Column("period_start", sa.Date()), sa.Column("period_end", sa.Date()),
            sa.Column("content_json", sa.Text(), nullable=False), sa.Column("source_memory_ids_json", sa.Text()), sa.Column("source_reflection_ids_json", sa.Text()),
            sa.Column("source_pattern_ids_json", sa.Text()), sa.Column("model_name", sa.String(120)), sa.Column("prompt_version", sa.String(40)),
            sa.Column("idempotency_key", sa.String(160)), sa.Column("deleted_at", sa.DateTime()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "idempotency_key", name="uq_memory_report_idempotency"),
        )
        for col in ("user_id", "report_type", "status", "deleted_at", "created_at"):
            op.create_index(f"ix_memory_reports_{col}", "memory_reports", [col])

    tracking_cols = {c["name"] for c in sa.inspect(bind).get_columns("tracking_records")}
    with op.batch_alter_table("tracking_records") as batch:
        if "companionship_status" not in tracking_cols:
            batch.add_column(sa.Column("companionship_status", sa.String(20)))
            batch.create_index("ix_tracking_records_companionship_status", ["companionship_status"])
        if "legacy_tracking_label" not in tracking_cols:
            batch.add_column(sa.Column("legacy_tracking_label", sa.String(80)))
    report_cols = {c["name"] for c in sa.inspect(bind).get_columns("reports")}
    if "legacy_report" not in report_cols:
        with op.batch_alter_table("reports") as batch:
            batch.add_column(sa.Column("legacy_report", sa.Boolean(), nullable=False, server_default=sa.false()))
            batch.create_index("ix_reports_legacy_report", ["legacy_report"])


def downgrade() -> None:
    with op.batch_alter_table("reports") as batch:
        batch.drop_index("ix_reports_legacy_report")
        batch.drop_column("legacy_report")
    with op.batch_alter_table("tracking_records") as batch:
        batch.drop_index("ix_tracking_records_companionship_status")
        batch.drop_column("legacy_tracking_label")
        batch.drop_column("companionship_status")
    for table in ("memory_reports", "daily_context_snapshots", "user_confirmed_patterns", "reflection_sessions", "memory_entries", "conversation_messages", "conversations"):
        op.drop_table(table)
