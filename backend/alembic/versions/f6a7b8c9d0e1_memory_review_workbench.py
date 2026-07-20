"""Memory review tasks, evidence and weekly reflection workflow.

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
"""
from alembic import op
import sqlalchemy as sa


revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "memory_review_tasks" not in tables:
        op.create_table(
            "memory_review_tasks",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("symbol", sa.String(20)),
            sa.Column("stock_name", sa.String(100)),
            sa.Column("source_memory_id", sa.Integer(), sa.ForeignKey("memory_entries.id")),
            sa.Column("source_reflection_id", sa.Integer(), sa.ForeignKey("reflection_sessions.id")),
            sa.Column("task_type", sa.String(30), nullable=False),
            sa.Column("due_at", sa.DateTime()),
            sa.Column("trigger_reason", sa.Text(), nullable=False),
            sa.Column("ai_suggested", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("started_at", sa.DateTime()),
            sa.Column("completed_at", sa.DateTime()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("archived_at", sa.DateTime()),
        )
        for name, cols in (
            ("ix_memory_review_tasks_user_id", ["user_id"]),
            ("ix_memory_review_tasks_symbol", ["symbol"]),
            ("ix_memory_review_tasks_source_memory_id", ["source_memory_id"]),
            ("ix_memory_review_tasks_source_reflection_id", ["source_reflection_id"]),
            ("ix_memory_review_tasks_task_type", ["task_type"]),
            ("ix_memory_review_tasks_due_at", ["due_at"]),
            ("ix_memory_review_tasks_status", ["status"]),
            ("ix_memory_review_tasks_archived_at", ["archived_at"]),
            ("ix_memory_review_tasks_user_status_due", ["user_id", "status", "due_at"]),
        ):
            op.create_index(name, "memory_review_tasks", cols)

    if "weekly_reflections" not in tables:
        op.create_table(
            "weekly_reflections",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("period_start", sa.Date(), nullable=False),
            sa.Column("period_end", sa.Date(), nullable=False),
            sa.Column("data_as_of", sa.Date()),
            sa.Column("draft_json", sa.Text(), nullable=False),
            sa.Column("confirmed_json", sa.Text()),
            sa.Column("source_memory_ids_json", sa.Text()),
            sa.Column("source_reflection_ids_json", sa.Text()),
            sa.Column("ai_provider", sa.String(120)),
            sa.Column("ai_model", sa.String(120)),
            sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
            sa.Column("user_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("generated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("confirmed_at", sa.DateTime()),
            sa.Column("archived_at", sa.DateTime()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "period_start", "period_end", "status", name="uq_weekly_reflection_user_period_status"),
        )
        for name, cols in (
            ("ix_weekly_reflections_user_id", ["user_id"]),
            ("ix_weekly_reflections_period_start", ["period_start"]),
            ("ix_weekly_reflections_period_end", ["period_end"]),
            ("ix_weekly_reflections_status", ["status"]),
            ("ix_weekly_reflections_archived_at", ["archived_at"]),
            ("ix_weekly_reflections_user_period", ["user_id", "period_start", "period_end"]),
        ):
            op.create_index(name, "weekly_reflections", cols)

    def add_columns(table: str, definitions: list[sa.Column]) -> None:
        existing = {c["name"] for c in sa.inspect(bind).get_columns(table)}
        with op.batch_alter_table(table) as batch:
            for column in definitions:
                if column.name not in existing:
                    batch.add_column(column)

    add_columns("conversations", [sa.Column("review_task_id", sa.Integer())])
    add_columns("memory_entries", [
        sa.Column("emotional_state", sa.String(80)),
        sa.Column("self_reported_position", sa.String(120)),
        sa.Column("expectation", sa.Text()),
        sa.Column("main_concern", sa.Text()),
        sa.Column("validation_question", sa.Text()),
        sa.Column("next_review_date", sa.Date()),
    ])
    add_columns("reflection_sessions", [
        sa.Column("source_memory_id", sa.Integer(), sa.ForeignKey("memory_entries.id", name="fk_reflections_source_memory_id")),
        sa.Column("review_task_id", sa.Integer()),
        sa.Column("market_snapshot_json", sa.Text()),
        sa.Column("data_as_of", sa.Date()),
        sa.Column("judgment_change", sa.Text()),
        sa.Column("feeling_change", sa.Text()),
        sa.Column("user_conclusion", sa.Text()),
        sa.Column("future_reminder", sa.Text()),
    ])
    add_columns("user_confirmed_patterns", [
        sa.Column("evidence_reflection_ids_json", sa.Text()),
        sa.Column("use_in_future_context", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("disabled_at", sa.DateTime()),
    ])

    index_specs = (
        ("conversations", "ix_conversations_review_task_id", ["review_task_id"]),
        ("memory_entries", "ix_memory_entries_next_review_date", ["next_review_date"]),
        ("reflection_sessions", "ix_reflection_sessions_source_memory_id", ["source_memory_id"]),
        ("reflection_sessions", "ix_reflection_sessions_review_task_id", ["review_task_id"]),
    )
    inspector = sa.inspect(bind)
    for table, name, cols in index_specs:
        if name not in {idx["name"] for idx in inspector.get_indexes(table)}:
            op.create_index(name, table, cols)


def downgrade() -> None:
    for table, indexes, columns in (
        ("user_confirmed_patterns", [], ["disabled_at", "use_in_future_context", "evidence_reflection_ids_json"]),
        ("reflection_sessions", ["ix_reflection_sessions_review_task_id", "ix_reflection_sessions_source_memory_id"], ["future_reminder", "user_conclusion", "feeling_change", "judgment_change", "data_as_of", "market_snapshot_json", "review_task_id", "source_memory_id"]),
        ("memory_entries", ["ix_memory_entries_next_review_date"], ["next_review_date", "validation_question", "main_concern", "expectation", "self_reported_position", "emotional_state"]),
        ("conversations", ["ix_conversations_review_task_id"], ["review_task_id"]),
    ):
        with op.batch_alter_table(table) as batch:
            for index in indexes:
                batch.drop_index(index)
            for column in columns:
                batch.drop_column(column)
    op.drop_table("weekly_reflections")
    op.drop_table("memory_review_tasks")
