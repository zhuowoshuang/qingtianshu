"""Add tracking lifecycle, event, risk, and review persistence."""
from alembic import op
import sqlalchemy as sa

revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    precreated = {"tracking_events", "tracking_risk_alerts", "tracking_review_tasks", "tracking_review_records"}
    if precreated.issubset(set(inspector.get_table_names())):
        columns = {column["name"] for column in inspector.get_columns("tracking_records")}
        indexes = {index["name"] for index in inspector.get_indexes("tracking_records")}
        with op.batch_alter_table("tracking_records") as batch_op:
            if "lifecycle_status" not in columns: batch_op.add_column(sa.Column("lifecycle_status", sa.String(20), nullable=False, server_default="active"))
            if "is_archived" not in columns: batch_op.add_column(sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()))
            if "completed_at" not in columns: batch_op.add_column(sa.Column("completed_at", sa.DateTime()))
            if "archived_at" not in columns: batch_op.add_column(sa.Column("archived_at", sa.DateTime()))
            if "ix_tracking_records_lifecycle_status" not in indexes: batch_op.create_index("ix_tracking_records_lifecycle_status", ["lifecycle_status"])
            if "ix_tracking_records_is_archived" not in indexes: batch_op.create_index("ix_tracking_records_is_archived", ["is_archived"])
        risk_columns = {column["name"] for column in sa.inspect(bind).get_columns("tracking_risk_alerts")}
        if "trigger_value" not in risk_columns:
            op.add_column("tracking_risk_alerts", sa.Column("trigger_value", sa.Float()))
        return
    with op.batch_alter_table("tracking_records") as batch_op:
        batch_op.add_column(sa.Column("lifecycle_status", sa.String(20), nullable=False, server_default="active"))
        batch_op.add_column(sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("completed_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("archived_at", sa.DateTime(), nullable=True))
        batch_op.create_index("ix_tracking_records_lifecycle_status", ["lifecycle_status"])
        batch_op.create_index("ix_tracking_records_is_archived", ["is_archived"])

    op.create_table("tracking_events",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("tracking_id", sa.Integer(), sa.ForeignKey("tracking_records.id"), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False), sa.Column("event_time", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("title", sa.String(160), nullable=False), sa.Column("description", sa.Text()), sa.Column("metadata_json", sa.Text()),
        sa.Column("dedupe_key", sa.String(160), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "tracking_id", "dedupe_key", name="uq_tracking_event_dedupe"))
    for name, cols in (("ix_tracking_events_user_id", ["user_id"]), ("ix_tracking_events_tracking_id", ["tracking_id"]), ("ix_tracking_events_event_type", ["event_type"]), ("ix_tracking_events_event_time", ["event_time"])):
        op.create_index(name, "tracking_events", cols)

    op.create_table("tracking_risk_alerts",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("tracking_id", sa.Integer(), sa.ForeignKey("tracking_records.id"), nullable=False), sa.Column("risk_type", sa.String(40), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False, server_default="notice"), sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("triggered_at", sa.DateTime(), nullable=False, server_default=sa.func.now()), sa.Column("acknowledged_at", sa.DateTime()), sa.Column("resolved_at", sa.DateTime()),
        sa.Column("trigger_value", sa.Float()), sa.Column("threshold_value", sa.Float()), sa.Column("evidence_json", sa.Text()), sa.Column("description", sa.Text(), nullable=False),
        sa.Column("dedupe_key", sa.String(160), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "tracking_id", "dedupe_key", name="uq_tracking_risk_dedupe"))
    for name, cols in (("ix_tracking_risk_alerts_user_id", ["user_id"]), ("ix_tracking_risk_alerts_tracking_id", ["tracking_id"]), ("ix_tracking_risk_alerts_risk_type", ["risk_type"]), ("ix_tracking_risk_alerts_severity", ["severity"]), ("ix_tracking_risk_alerts_status", ["status"])):
        op.create_index(name, "tracking_risk_alerts", cols)

    op.create_table("tracking_review_tasks",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("tracking_id", sa.Integer(), sa.ForeignKey("tracking_records.id"), nullable=False), sa.Column("horizon", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"), sa.Column("due_at", sa.DateTime()), sa.Column("completed_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "tracking_id", "horizon", name="uq_tracking_review_task_horizon"))
    for name, cols in (("ix_tracking_review_tasks_user_id", ["user_id"]), ("ix_tracking_review_tasks_tracking_id", ["tracking_id"]), ("ix_tracking_review_tasks_status", ["status"])):
        op.create_index(name, "tracking_review_tasks", cols)

    op.create_table("tracking_review_records",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("tracking_id", sa.Integer(), sa.ForeignKey("tracking_records.id"), nullable=False), sa.Column("task_id", sa.Integer(), sa.ForeignKey("tracking_review_tasks.id")),
        sa.Column("conclusion", sa.Text(), nullable=False), sa.Column("outcome_assessment", sa.String(40)), sa.Column("lessons", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()))
    for name, cols in (("ix_tracking_review_records_user_id", ["user_id"]), ("ix_tracking_review_records_tracking_id", ["tracking_id"]), ("ix_tracking_review_records_task_id", ["task_id"])):
        op.create_index(name, "tracking_review_records", cols)


def downgrade() -> None:
    op.drop_table("tracking_review_records")
    op.drop_table("tracking_review_tasks")
    op.drop_table("tracking_risk_alerts")
    op.drop_table("tracking_events")
    with op.batch_alter_table("tracking_records") as batch_op:
        batch_op.drop_index("ix_tracking_records_is_archived")
        batch_op.drop_index("ix_tracking_records_lifecycle_status")
        batch_op.drop_column("archived_at")
        batch_op.drop_column("completed_at")
        batch_op.drop_column("is_archived")
        batch_op.drop_column("lifecycle_status")
