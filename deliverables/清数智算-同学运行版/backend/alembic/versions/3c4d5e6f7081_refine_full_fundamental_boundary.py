"""Refine full fundamental boundary: dividend is optional in the scoring model."""
from __future__ import annotations

import json
from datetime import date
from alembic import op
import sqlalchemy as sa

revision = "3c4d5e6f7081"
down_revision = "2b3c4d5e6f70"
branch_labels = None
depends_on = None
REQUIRED = ("roe", "operating_cashflow", "gross_margin", "debt_ratio", "revenue_yoy", "net_profit_yoy")


def _date(value):
    if value is None:
        return None
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def upgrade() -> None:
    conn = op.get_bind()
    scores = conn.execute(sa.text("SELECT id, stock_id, score_date, score_source FROM stock_scores")).mappings().all()
    fins = {}
    for row in conn.execute(sa.text("SELECT * FROM financial_metrics")).mappings():
        fins.setdefault(row["stock_id"], []).append(row)
    prices = {}
    for row in conn.execute(sa.text("SELECT stock_id, trade_date, pe, pb, close FROM daily_prices")):
        prices.setdefault(row[0], []).append(row)
    tech = {row[0] for row in conn.execute(sa.text("SELECT DISTINCT stock_id FROM technical_indicators"))}
    updates = []
    for score in scores:
        sid, score_date = score["stock_id"], _date(score["score_date"])
        fr = [r for r in fins.get(sid, []) if (_date(r.get("available_at")) or _date(r.get("announcement_date")) or _date(r.get("report_date")) or _date(r.get("period_end")) or date.min) <= score_date]
        fr.sort(key=lambda r: (_date(r.get("available_at")) or _date(r.get("announcement_date")) or _date(r.get("report_date")) or _date(r.get("period_end")) or date.min, r.get("id") or 0), reverse=True)
        latest_fin = fr[0] if fr else None
        missing_fin = [f for f in REQUIRED if not latest_fin or latest_fin.get(f) is None]
        pr = [r for r in prices.get(sid, []) if _date(r[1]) <= score_date]
        latest_price = max(pr, key=lambda r: str(r[1]), default=None)
        missing_val = [f for f, i in (("pe", 2), ("pb", 3)) if not latest_price or latest_price[i] is None]
        has_price = bool(latest_price and latest_price[4] is not None)
        has_fin = latest_fin is not None
        full = has_price and not missing_fin and not missing_val and sid in tech
        if score["score_source"] == "quick_seed_demo":
            mode, completeness, missing = "demo", 0.0, ["source"]
        elif score["score_source"] != "real_calculated" or score["score_source"] is None:
            mode, completeness, missing = "unknown", None, ["score_source"]
        elif full:
            mode, completeness, missing = "full_fundamental", 1.0, []
        elif has_fin:
            mode, completeness = "partial_fundamental", 0.5
            missing = [f"financial.{f}" for f in missing_fin] + missing_val + ([] if sid in tech else ["technical"])
        elif has_price:
            mode, completeness = "price_driven", 0.25
            missing = ["financial"] + missing_val + ([] if sid in tech else ["technical"])
        else:
            mode, completeness, missing = "insufficient", 0.0, ["price", "financial", "valuation", "technical"]
        updates.append({"id": score["id"], "mode": mode, "completeness": completeness, "missing": json.dumps(missing, ensure_ascii=False), "batch": f"score-{score_date}", "as_of": score_date})
    if updates:
        conn.execute(sa.text("UPDATE stock_scores SET calculation_mode=:mode, completeness_score=:completeness, missing_fields=:missing, batch_id=:batch, as_of=:as_of WHERE id=:id"), updates)
    conn.execute(sa.text("UPDATE trade_signals SET calculation_mode=COALESCE((SELECT s.calculation_mode FROM stock_scores s WHERE s.stock_id=trade_signals.stock_id AND s.score_date=trade_signals.signal_date),'unknown'), completeness_score=(SELECT s.completeness_score FROM stock_scores s WHERE s.stock_id=trade_signals.stock_id AND s.score_date=trade_signals.signal_date), missing_fields=(SELECT s.missing_fields FROM stock_scores s WHERE s.stock_id=trade_signals.stock_id AND s.score_date=trade_signals.signal_date), batch_id='signal-' || signal_date, as_of=signal_date, signal_scope='research_only'"))


def downgrade() -> None:
    pass
