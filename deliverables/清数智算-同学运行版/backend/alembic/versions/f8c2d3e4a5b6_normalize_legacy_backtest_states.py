"""normalize legacy backtest states

Revision ID: f8c2d3e4a5b6
Revises: e7b1c2d3a4f5
Create Date: 2026-07-14 00:02:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f8c2d3e4a5b6"
down_revision: Union[str, None] = "e7b1c2d3a4f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text("UPDATE backtest_tasks SET status = 'completed' WHERE status = 'success'"))
    op.execute(
        sa.text(
            "UPDATE backtest_tasks SET "
            "status = 'failed', "
            "error_message = COALESCE(error_message, 'legacy task had unsupported status') "
            "WHERE status NOT IN ('pending','running','partially_completed','completed','failed','cancelled','expired')"
        )
    )
    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            "SELECT id, task_id, request_id, idempotency_key, current_step, status, "
            "finished_at, created_at FROM backtest_tasks"
        )
    ).mappings()
    terminal_states = {"completed", "failed", "cancelled", "expired"}
    for row in rows:
        finished_at = row["finished_at"]
        if row["status"] in terminal_states and finished_at is None:
            finished_at = row["created_at"]
        connection.execute(
            sa.text(
                "UPDATE backtest_tasks SET task_id=:task_id, request_id=:request_id, "
                "idempotency_key=:idempotency_key, current_step=:current_step, finished_at=:finished_at "
                "WHERE id=:id"
            ),
            {
                "id": row["id"],
                "task_id": row["task_id"] or f"legacy-{row['id']:029d}",
                "request_id": row["request_id"] or f"legacy-request-{row['id']}",
                "idempotency_key": row["idempotency_key"] or f"legacy:{row['id']}",
                "current_step": row["current_step"] or row["status"],
                "finished_at": finished_at,
            },
        )


def downgrade() -> None:
    # Data-state normalization is intentionally forward-only. Reverting the
    # application does not require restoring unsupported legacy states.
    pass
