"""async backtest worker contract

Revision ID: e7b1c2d3a4f5
Revises: c4a16fac54fd
Create Date: 2026-07-13 23:35:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e7b1c2d3a4f5"
down_revision: Union[str, None] = "c4a16fac54fd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("backtest_tasks", sa.Column("payload_json", sa.Text(), nullable=True))
    op.add_column("backtest_tasks", sa.Column("queue_name", sa.String(length=50), nullable=True))
    op.add_column("backtest_tasks", sa.Column("worker_id", sa.String(length=64), nullable=True))
    op.add_column("backtest_tasks", sa.Column("cancel_requested", sa.Boolean(), server_default=sa.text("0"), nullable=False))
    op.add_column("backtest_tasks", sa.Column("max_attempts", sa.Integer(), server_default=sa.text("2"), nullable=False))
    op.add_column("backtest_tasks", sa.Column("queued_at", sa.DateTime(), nullable=True))
    op.add_column("backtest_tasks", sa.Column("heartbeat_at", sa.DateTime(), nullable=True))
    op.create_index(op.f("ix_backtest_tasks_worker_id"), "backtest_tasks", ["worker_id"], unique=False)
    op.create_index(op.f("ix_backtest_tasks_heartbeat_at"), "backtest_tasks", ["heartbeat_at"], unique=False)
    op.execute(
        sa.text(
            "INSERT INTO settings (key, value, description) "
            "SELECT 'runtime.async_backtest_enabled', 'false', '使用 Redis 持久队列和独立 Worker 执行回测' "
            "WHERE NOT EXISTS (SELECT 1 FROM settings WHERE key = 'runtime.async_backtest_enabled')"
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM settings WHERE key = 'runtime.async_backtest_enabled'"))
    op.drop_index(op.f("ix_backtest_tasks_heartbeat_at"), table_name="backtest_tasks")
    op.drop_index(op.f("ix_backtest_tasks_worker_id"), table_name="backtest_tasks")
    op.drop_column("backtest_tasks", "heartbeat_at")
    op.drop_column("backtest_tasks", "queued_at")
    op.drop_column("backtest_tasks", "max_attempts")
    op.drop_column("backtest_tasks", "cancel_requested")
    op.drop_column("backtest_tasks", "worker_id")
    op.drop_column("backtest_tasks", "queue_name")
    op.drop_column("backtest_tasks", "payload_json")
