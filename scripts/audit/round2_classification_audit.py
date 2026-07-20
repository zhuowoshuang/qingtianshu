"""Read-only second-round credibility audit for scoring classifications."""
from __future__ import annotations

import csv
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "backend" / "stock_agent.db"
REPORTS = ROOT / "reports"
REQUIRED_FINANCIAL = ("roe", "operating_cashflow", "gross_margin", "debt_ratio", "revenue_yoy", "net_profit_yoy")


def main() -> None:
    uri = f"file:{DB.as_posix()}?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    db.row_factory = sqlite3.Row
    scores = db.execute("SELECT * FROM stock_scores ORDER BY id").fetchall()
    stocks = {r["id"]: r for r in db.execute("SELECT id, symbol, name, market FROM stocks")}
    fin = defaultdict(list)
    for row in db.execute("SELECT * FROM financial_metrics"):
        fin[row["stock_id"]].append(row)
    prices = defaultdict(list)
    for row in db.execute("SELECT stock_id, trade_date, pe, pb, dividend_yield, market_cap, close FROM daily_prices"):
        prices[row["stock_id"]].append(row)
    tech = defaultdict(int)
    for row in db.execute("SELECT stock_id, COUNT(*) AS n FROM technical_indicators GROUP BY stock_id"):
        tech[row["stock_id"]] = row["n"]

    rows = []
    samples = defaultdict(list)
    mode_counts = Counter()
    unique_mode_counts = Counter()
    for score in scores:
        sid = score["stock_id"]
        stock = stocks.get(sid)
        fs = [r for r in fin.get(sid, []) if str(r["available_at"] or r["announcement_date"] or r["report_date"] or r["period_end"] or "")[:10] <= str(score["score_date"])]
        ps = [p for p in prices.get(sid, []) if p["trade_date"] <= str(score["score_date"])]
        latest_fin = max(fs, key=lambda r: (r["available_at"] or r["announcement_date"] or r["report_date"] or r["period_end"] or ""), default=None)
        missing_fin = [f for f in REQUIRED_FINANCIAL if not latest_fin or latest_fin[f] is None]
        latest_price = max(ps, key=lambda r: r["trade_date"], default=None)
        missing_valuation = [f for f in ("pe", "pb") if not latest_price or latest_price[f] is None]
        has_price = bool(ps and latest_price and latest_price["close"] is not None)
        has_financial = bool(latest_fin)
        has_technical = tech[sid] > 0
        full_evidence = has_price and not missing_fin and not missing_valuation and has_technical
        if score["score_source"] == "quick_seed_demo":
            expected = "demo"
        elif score["score_source"] != "real_calculated" or score["score_source"] is None:
            expected = "unknown"
        elif full_evidence:
            expected = "full_fundamental"
        elif has_financial:
            expected = "partial_fundamental"
        elif has_price:
            expected = "price_driven"
        else:
            expected = "insufficient"
        mode = score["calculation_mode"] or "unknown"
        mode_counts[mode] += 1
        unique_mode_counts[(mode, sid)] += 1
        rows.append({
            "score_id": score["id"], "symbol": stock["symbol"] if stock else None,
            "score_date": score["score_date"], "stored_mode": mode, "expected_mode": expected,
            "classification_match": mode == expected, "completeness_score": score["completeness_score"],
            "missing_fields": json.dumps(score["missing_fields"], ensure_ascii=False),
            "financial_rows": len(fs), "financial_required_missing": ",".join(missing_fin),
            "valuation_missing": ",".join(missing_valuation), "technical_rows": tech[sid],
            "price_rows_as_of": len(ps), "as_of": score["as_of"], "batch_id": score["batch_id"],
            "rating": score["rating"], "score_source": score["score_source"],
        })
        if len(samples[mode]) < 30:
            samples[mode].append(rows[-1])

    with (REPORTS / "round2-classification-audit.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=rows[0].keys())
        writer.writeheader(); writer.writerows(rows)
    sample_rows = [row for values in samples.values() for row in values]
    with (REPORTS / "round2-classification-samples.csv").open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=sample_rows[0].keys())
        writer.writeheader(); writer.writerows(sample_rows)
    summary = {
        "score_records": len(scores), "mode_counts": dict(mode_counts),
        "unique_stock_counts": dict(Counter({mode: sum(1 for (m, _), n in unique_mode_counts.items() if m == mode) for mode in mode_counts})),
        "financial_unique_stocks": len(fin),
        "full_evidence_unique_stocks": len({sid for sid, fs in fin.items() if any(all(r[f] is not None for f in REQUIRED_FINANCIAL) for r in fs)}),
        "stored_unknown_or_insufficient": sum(1 for r in rows if r["stored_mode"] in {"unknown", "insufficient"}),
        "stored_full_without_required_financial": sum(1 for r in rows if r["stored_mode"] == "full_fundamental" and r["financial_required_missing"]),
        "stored_partial_without_financial": sum(1 for r in rows if r["stored_mode"] == "partial_fundamental" and r["financial_rows"] == 0),
        "classification_mismatches": sum(1 for r in rows if not r["classification_match"]),
        "duplicate_symbol_count": db.execute("SELECT COUNT(*) FROM (SELECT symbol FROM stocks GROUP BY symbol HAVING COUNT(*) > 1)").fetchone()[0],
    }
    (REPORTS / "round2-classification-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    db.close()


if __name__ == "__main__":
    main()
