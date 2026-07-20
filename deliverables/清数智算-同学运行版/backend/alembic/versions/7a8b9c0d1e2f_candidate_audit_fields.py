"""Add non-destructive audit fields required by the Round 4 candidate contract."""

from alembic import op
import sqlalchemy as sa


revision = "7a8b9c0d1e2f"
down_revision = "6f708192a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # SQLite rejects non-constant defaults in ALTER TABLE.  These are nullable
    # compatibility columns; new records get timestamps from the ORM model.
    op.add_column("candidate_batches", sa.Column("created_at", sa.DateTime(), nullable=True))
    op.add_column("candidate_batches", sa.Column("updated_at", sa.DateTime(), nullable=True))
    op.add_column("candidate_items", sa.Column("stock_name", sa.String(length=100), nullable=True))
    op.add_column("candidate_items", sa.Column("data_as_of", sa.Date(), nullable=True))
    op.add_column("candidate_items", sa.Column("created_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("candidate_items", "created_at")
    op.drop_column("candidate_items", "data_as_of")
    op.drop_column("candidate_items", "stock_name")
    op.drop_column("candidate_batches", "updated_at")
    op.drop_column("candidate_batches", "created_at")
