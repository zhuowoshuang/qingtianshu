"""Prevent incomplete scores from exposing directional signal semantics."""
from alembic import op
import sqlalchemy as sa

revision = "4d5e6f708192"
down_revision = "3c4d5e6f7081"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text(
        """
        UPDATE trade_signals
        SET signal_type = 'DATA_INSUFFICIENT',
            signal_strength = 0,
            suggested_position = NULL,
            entry_price = NULL,
            target_price = NULL,
            stop_loss_price = NULL,
            holding_period = NULL,
            signal_scope = 'research_only'
        WHERE calculation_mode <> 'full_fundamental'
           OR calculation_mode IS NULL
        """
    ))


def downgrade() -> None:
    # Directional labels cannot be reconstructed safely from historical data.
    pass
