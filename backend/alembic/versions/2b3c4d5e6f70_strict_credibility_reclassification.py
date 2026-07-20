"""Reclassify scores using the fields consumed by the scoring model."""
from __future__ import annotations

import json
from datetime import date
from alembic import op
import sqlalchemy as sa

revision = "2b3c4d5e6f70"
down_revision = "1a2b3c4d5e6f"
branch_labels = None
depends_on = None

REQUIRED_FINANCIAL = ("roe", "operating_cashflow", "gross_margin", "debt_ratio", "revenue_yoy", "net_profit_yoy")


def _as_date(value):
    if value is None:
        return None
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def upgrade() -> None:
    conn = op.get_bind()
    scores = conn.execute(sa.text("SELECT id, stock_id, score_date, score_source FROM stock_scores")).mappings().all()
    financial = {}
    for row in conn.execute(sa.text("SELECT * FROM financial_metrics")).mappings():
        financial.setdefault(row["stock_id"], []).append(row)
    prices = {}
    for row in conn.execute(sa.text("SELECT stock_id, trade_date, pe, pb, dividend_yield, close FROM daily_prices")):
        prices.setdefault(row[0], []).append(row)
    technical = {row[0] for row in conn.execute(sa.text("SELECT DISTINCT stock_id FROM technical_indicators"))}

    updates = []
    for score in scores:
        sid = score["stock_id"]
        score_date = _as_date(score["score_date"])
        fin_rows = [r for r in financial.get(sid, []) if (_as_date(r.get("available_at")) or _as_date(r.get("announcement_date")) or _as_date(r.get("report_date")) or _as_date(r.get("period_end")) or date.min) <= score_date]
        fin_rows.sort(key=lambda r: (_as_date(r.get("available_at")) or _as_date(r.get("announcement_date")) or _as_date(r.get("report_date")) or _as_date(r.get("period_end")) or date.min, r.get("id") or 0), reverse=True)
        latest_fin = fin_rows[0] if fin_rows else None
        missing_fin = [field for field in REQUIRED_FINANCIAL if not latest_fin or latest_fin.get(field) is None]
        price_rows = [r for r in prices.get(sid, []) if _as_date(r[1]) <= score_date]
        latest_price = max(price_rows, key=lambda r: str(r[1]), default=None)
        missing_valuation = [field for field, index in (("pe", 2), ("pb", 3), ("dividend_yield", 4)) if not latest_price or latest_price[index] is None]
        has_price = bool(latest_price and latest_price[5] is not None)
        has_financial = latest_fin is not None
        full = has_price and not missing_fin and not missing_valuation and sid in technical
        if score["score_source"] == "quick_seed_demo":
            mode, completeness = "demo", 0.0
            missing = ["source"]
        elif score["score_source"] != "real_calculated" or score["score_source"] is None:
            mode, completeness = "unknown", None
            missing = ["score_source"]
        elif full:
            mode, completeness, missing = "full_fundamental", 1.0, []
        elif has_financial:
            mode, completeness = "partial_fundamental", 0.5
            missing = [f"financial.{field}" for field in missing_fin] + missing_valuation + ([] if sid in technical else ["technical"])
        elif has_price:
            mode, completeness = "price_driven", 0.25
            missing = ["financial"] + missing_valuation + ([] if sid in technical else ["technical"])
        else:
            mode, completeness = "insufficient", 0.0
            missing = ["price", "financial", "valuation", "technical"]
        updates.append({"id": score["id"], "mode": mode, "completeness": completeness, "missing": json.dumps(missing, ensure_ascii=False), "batch": f"score-{score_date}", "as_of": score_date})

    if updates:
        conn.execute(sa.text("UPDATE stock_scores SET calculation_mode=:mode, completeness_score=:completeness, missing_fields=:missing, batch_id=:batch, as_of=:as_of WHERE id=:id"), updates)
    conn.execute(sa.text("""
        UPDATE trade_signals SET calculation_mode = COALESCE((SELECT s.calculation_mode FROM stock_scores s WHERE s.stock_id=trade_signals.stock_id AND s.score_date=trade_signals.signal_date), 'unknown'),
          completeness_score = (SELECT s.completeness_score FROM stock_scores s WHERE s.stock_id=trade_signals.stock_id AND s.score_date=trade_signals.signal_date),
          missing_fields = (SELECT s.missing_fields FROM stock_scores s WHERE s.stock_id=trade_signals.stock_id AND s.score_date=trade_signals.signal_date),
          batch_id = 'signal-' || signal_date, as_of = signal_date, signal_scope = 'research_only'
    """))


def downgrade() -> None:
    # The previous migration remains structurally valid; downgrade restores its broad classification.
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE stock_scores SET calculation_mode=CASE WHEN score_source='quick_seed_demo' THEN 'demo' WHEN score_source='real_calculated' THEN 'price_driven' ELSE 'unknown' END"))
