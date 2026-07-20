"""Persist scoring credibility state without changing score values."""
from alembic import op
import sqlalchemy as sa

revision = "1a2b3c4d5e6f"
down_revision = "f8c2d3e4a5b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table, columns in {
        "stock_scores": [
            sa.Column("calculation_mode", sa.String(32), nullable=True),
            sa.Column("completeness_score", sa.Float(), nullable=True),
            sa.Column("missing_fields", sa.JSON(), nullable=True),
            sa.Column("batch_id", sa.String(80), nullable=True),
            sa.Column("as_of", sa.Date(), nullable=True),
        ],
        "trade_signals": [
            sa.Column("calculation_mode", sa.String(32), nullable=True),
            sa.Column("completeness_score", sa.Float(), nullable=True),
            sa.Column("missing_fields", sa.JSON(), nullable=True),
            sa.Column("batch_id", sa.String(80), nullable=True),
            sa.Column("as_of", sa.Date(), nullable=True),
            sa.Column("signal_scope", sa.String(32), nullable=True),
        ],
    }.items():
        for column in columns:
            op.add_column(table, column)

    op.execute(sa.text("""
        UPDATE stock_scores SET calculation_mode = CASE
          WHEN score_source = 'quick_seed_demo' THEN 'demo'
          WHEN score_source <> 'real_calculated' OR score_source IS NULL THEN 'unknown'
          WHEN EXISTS (SELECT 1 FROM daily_prices p WHERE p.stock_id = stock_scores.stock_id AND p.trade_date <= stock_scores.score_date)
               AND EXISTS (SELECT 1 FROM financial_metrics f WHERE f.stock_id = stock_scores.stock_id)
               AND EXISTS (SELECT 1 FROM technical_indicators t WHERE t.stock_id = stock_scores.stock_id AND t.trade_date <= stock_scores.score_date)
               AND EXISTS (SELECT 1 FROM daily_prices p WHERE p.stock_id = stock_scores.stock_id AND p.trade_date <= stock_scores.score_date AND p.pe IS NOT NULL AND p.pb IS NOT NULL)
            THEN 'full_fundamental'
          WHEN EXISTS (SELECT 1 FROM financial_metrics f WHERE f.stock_id = stock_scores.stock_id) THEN 'partial_fundamental'
          WHEN EXISTS (SELECT 1 FROM daily_prices p WHERE p.stock_id = stock_scores.stock_id AND p.trade_date <= stock_scores.score_date) THEN 'price_driven'
          ELSE 'insufficient' END,
          batch_id = 'score-' || score_date, as_of = score_date
    """))
    op.execute(sa.text("""
        UPDATE stock_scores SET completeness_score = CASE calculation_mode
          WHEN 'full_fundamental' THEN 1.0 WHEN 'partial_fundamental' THEN 0.5
          WHEN 'price_driven' THEN 0.25 ELSE 0.0 END,
          missing_fields = CASE calculation_mode WHEN 'full_fundamental' THEN '[]'
          WHEN 'partial_fundamental' THEN '["valuation_or_technical"]'
          WHEN 'price_driven' THEN '["financial","valuation","technical"]'
          WHEN 'insufficient' THEN '["price","financial","valuation","technical"]'
          ELSE '["score_source"]' END
    """))
    op.execute(sa.text("""
        UPDATE trade_signals SET calculation_mode = COALESCE((SELECT s.calculation_mode FROM stock_scores s WHERE s.stock_id = trade_signals.stock_id AND s.score_date = trade_signals.signal_date), 'unknown'),
          completeness_score = (SELECT s.completeness_score FROM stock_scores s WHERE s.stock_id = trade_signals.stock_id AND s.score_date = trade_signals.signal_date),
          missing_fields = (SELECT s.missing_fields FROM stock_scores s WHERE s.stock_id = trade_signals.stock_id AND s.score_date = trade_signals.signal_date),
          batch_id = 'signal-' || signal_date, as_of = signal_date, signal_scope = 'research_only'
    """))
    op.create_index("ix_stock_scores_batch_id", "stock_scores", ["batch_id"])
    op.create_index("ix_trade_signals_batch_id", "trade_signals", ["batch_id"])


def downgrade() -> None:
    op.drop_index("ix_trade_signals_batch_id", table_name="trade_signals")
    op.drop_index("ix_stock_scores_batch_id", table_name="stock_scores")
    for col in ("signal_scope", "as_of", "batch_id", "missing_fields", "completeness_score", "calculation_mode"):
        op.drop_column("trade_signals", col)
    for col in ("as_of", "batch_id", "missing_fields", "completeness_score", "calculation_mode"):
        op.drop_column("stock_scores", col)
