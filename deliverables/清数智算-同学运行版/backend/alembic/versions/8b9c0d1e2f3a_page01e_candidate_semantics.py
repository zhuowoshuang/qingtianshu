"""Add explicit candidate environment and qualification semantics."""

from alembic import op
import sqlalchemy as sa


revision = "8b9c0d1e2f3a"
down_revision = "7a8b9c0d1e2f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("candidate_batches", sa.Column("environment_mode", sa.String(length=30), nullable=False, server_default="production"))
    op.add_column("candidate_batches", sa.Column("data_nature", sa.String(length=30), nullable=False, server_default="real_market"))
    op.add_column("candidate_batches", sa.Column("data_source_name", sa.String(length=100), nullable=True))
    op.add_column("candidate_items", sa.Column("qualification_status", sa.String(length=30), nullable=False, server_default="qualified_candidate"))


def downgrade() -> None:
    op.drop_column("candidate_items", "qualification_status")
    op.drop_column("candidate_batches", "data_source_name")
    op.drop_column("candidate_batches", "data_nature")
    op.drop_column("candidate_batches", "environment_mode")
