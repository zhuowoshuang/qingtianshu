"""Add non-destructive report archive fields."""
from alembic import op
import sqlalchemy as sa

revision = "a1b2c3d4e5f6"
down_revision = "9c0d1e2f3a4b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind(); columns = {column["name"] for column in sa.inspect(bind).get_columns("reports")}
    for column in (sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()), sa.Column("archived_at", sa.DateTime()), sa.Column("updated_at", sa.DateTime())):
        if column.name not in columns: op.add_column("reports", column)
    op.execute(sa.text("UPDATE reports SET updated_at=CURRENT_TIMESTAMP WHERE updated_at IS NULL"))
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("reports")}
    for name, cols in (("ix_reports_is_archived", ["is_archived"]), ("ix_reports_archived_at", ["archived_at"]), ("ix_reports_updated_at", ["updated_at"])):
        if name not in indexes: op.create_index(name, "reports", cols)


def downgrade() -> None:
    op.drop_index("ix_reports_updated_at", table_name="reports")
    op.drop_index("ix_reports_archived_at", table_name="reports")
    op.drop_index("ix_reports_is_archived", table_name="reports")
    op.drop_column("reports", "updated_at")
    op.drop_column("reports", "archived_at")
    op.drop_column("reports", "is_archived")
