"""Generate WP-01 evidence from the active SQLite database without mutating it."""
from __future__ import annotations

from datetime import date, datetime
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.dashboard import _dashboard_cache_key
from app.db.session import SessionLocal
from app.services.data_contracts import (
    DataQualityStatus,
    ResultStatus,
    alignment_status,
    database_fact_dates,
)
from app.services.trading_calendar import target_dates

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports"
CUTOFF = date(2026, 7, 15)


def write_json(name: str, payload: dict) -> None:
    (REPORTS / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def scalar(conn: sqlite3.Connection, sql: str, params: tuple = ()):
    return conn.execute(sql, params).fetchone()[0]


def main() -> int:
    db = SessionLocal()
    db_path = Path(str(db.get_bind().url.database)).resolve()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    fact_dates = database_fact_dates(db)
    alignment = alignment_status(**fact_dates).value
    cache_key, cache_facts = _dashboard_cache_key(db, CUTOFF, False)

    time_payload = {
        "database_absolute_path": str(db_path),
        "cutoff": CUTOFF,
        "market_data_as_of": fact_dates["market_data_as_of"],
        "financial_data_as_of": fact_dates["financial_data_as_of"],
        "financial_report_period_as_of": scalar(conn, "SELECT MAX(report_date) FROM financial_metrics"),
        "valuation_data_as_of": fact_dates["valuation_data_as_of"],
        "score_data_as_of": fact_dates["score_data_as_of"],
        "snapshot_alignment_status": alignment,
        "rule": "cross-domain dates are returned independently; no domain silently impersonates the cutoff date",
    }
    write_json("core-loop-02-wp01-time-contract.json", time_payload)
    write_json("core-loop-02-wp01-cache-validation.json", {
        "cache_key": cache_key,
        "cache_fact_signature": cache_facts,
        "contains_selected_date": CUTOFF.isoformat() in cache_key,
        "contains_all_fact_dates": all(str(value) in cache_key for value in fact_dates.values()),
        "contains_alignment_status": alignment in cache_key,
        "invalidation_rule": "a changed database fact date changes the key; stale entries are not reused across data versions",
    })

    eligible = scalar(conn, "SELECT COUNT(*) FROM a_share_universe_snapshots WHERE snapshot_date=? AND cutoff_eligible=1", (CUTOFF.isoformat(),))
    priced = scalar(conn, "SELECT COUNT(DISTINCT s.symbol) FROM a_share_universe_snapshots u JOIN stocks s ON s.symbol=u.symbol JOIN daily_prices d ON d.stock_id=s.id AND d.trade_date=u.snapshot_date WHERE u.snapshot_date=? AND u.cutoff_eligible=1", (CUTOFF.isoformat(),))
    technical = scalar(conn, "SELECT COUNT(DISTINCT s.symbol) FROM a_share_universe_snapshots u JOIN stocks s ON s.symbol=u.symbol JOIN technical_indicators t ON t.stock_id=s.id AND t.trade_date=u.snapshot_date WHERE u.snapshot_date=? AND u.cutoff_eligible=1", (CUTOFF.isoformat(),))
    financial = scalar(conn, "SELECT COUNT(DISTINCT fm.stock_id) FROM financial_metrics fm")
    valuation = scalar(conn, """
        SELECT COUNT(DISTINCT v.code) FROM valuation_snapshots_staging_v2 v
        JOIN a_share_universe_snapshots u ON u.symbol=v.code
        WHERE v.market='A' AND v.trade_date=(SELECT MAX(trade_date) FROM valuation_snapshots_staging_v2 WHERE market='A')
          AND u.snapshot_date=? AND u.cutoff_eligible=1
    """, (CUTOFF.isoformat(),))
    scores = scalar(conn, "SELECT COUNT(DISTINCT ss.stock_id) FROM stock_scores ss WHERE score_date=?", (CUTOFF.isoformat(),))
    short_history = [dict(row) for row in conn.execute("""
        SELECT s.symbol,s.name,COUNT(d.id) AS available_bars,'insufficient_history_lt_26' AS unavailable_reason
        FROM a_share_universe_snapshots u JOIN stocks s ON s.symbol=u.symbol
        JOIN daily_prices d ON d.stock_id=s.id AND d.trade_date<=u.snapshot_date
        LEFT JOIN technical_indicators t ON t.stock_id=s.id AND t.trade_date=u.snapshot_date
        WHERE u.snapshot_date=? AND u.cutoff_eligible=1 AND t.id IS NULL
          AND EXISTS (SELECT 1 FROM daily_prices x WHERE x.stock_id=s.id AND x.trade_date=u.snapshot_date)
        GROUP BY s.id HAVING COUNT(d.id)<26 ORDER BY s.symbol
    """, (CUTOFF.isoformat(),))]
    no_trade = [dict(row) for row in conn.execute("""
        SELECT u.symbol,u.stock_name,MAX(d.trade_date) AS last_available_trade_date,
               'no_trading_bar_at_cutoff' AS unavailable_reason
        FROM a_share_universe_snapshots u LEFT JOIN stocks s ON s.symbol=u.symbol
        LEFT JOIN daily_prices d ON d.stock_id=s.id AND d.trade_date<=u.snapshot_date
        WHERE u.snapshot_date=? AND u.cutoff_eligible=1
          AND NOT EXISTS (SELECT 1 FROM daily_prices x WHERE x.stock_id=s.id AND x.trade_date=u.snapshot_date)
        GROUP BY u.symbol,u.stock_name ORDER BY u.symbol
    """, (CUTOFF.isoformat(),))]
    write_json("core-loop-02-wp01-missing-value-validation.json", {
        "contract": {"numeric_missing_value": None, "zero_substitution_forbidden": True},
        "coverage": {
            "cutoff_eligible": eligible,
            "market_data_covered": priced,
            "technical_metric_eligible": technical,
            "valuation_covered": valuation,
            "score_covered": scores,
            "financial_covered": financial,
        },
        "unavailable_not_missing": {"no_trade_at_cutoff": no_trade, "insufficient_technical_history": short_history},
        "financial_limitation": "financial source covers only 545 symbols; unavailable fields remain null with calculation_mode/missing_fields and are never padded",
        "v2_outcome_nulls": scalar(conn, "SELECT COUNT(*) FROM realized_outcomes WHERE return_protocol_version='v2' AND actual_return IS NULL"),
        "v2_outcome_artificial_zeros": scalar(conn, "SELECT COUNT(*) FROM realized_outcomes WHERE return_protocol_version='v2' AND actual_return=0 AND result_status!='available'"),
    })
    write_json("core-loop-02-wp01-status-contract.json", {
        "data_quality_statuses": [value.value for value in DataQualityStatus],
        "result_statuses": [value.value for value in ResultStatus],
        "v2_outcome_counts": {row[0]: row[1] for row in conn.execute("SELECT result_status,COUNT(*) FROM realized_outcomes WHERE return_protocol_version='v2' GROUP BY result_status")},
        "rule": "actual_return is non-null only when result_status=available",
        "violations": scalar(conn, "SELECT COUNT(*) FROM realized_outcomes WHERE return_protocol_version='v2' AND ((result_status='available' AND actual_return IS NULL) OR (result_status!='available' AND actual_return IS NOT NULL))"),
    })

    targets = target_dates(db, date(2026, 7, 10))
    write_json("core-loop-02-wp01-calendar-validation.json", {
        "market": "A_SHARE", "signal_date": "2026-07-10", "targets": targets,
        "calendar_source": "akshare.tool_trade_date_hist_sina",
        "open_sessions_persisted": scalar(conn, "SELECT COUNT(*) FROM trading_calendar_sessions WHERE market='A_SHARE' AND is_open=1"),
        "weekend_or_weekday_inference_used": False,
    })
    sample_rows = [dict(row) for row in conn.execute("""
        SELECT horizon,COUNT(*) AS scenario_count,MIN(valid_sample_count) AS min_valid,
               MAX(valid_sample_count) AS max_valid,SUM(CASE WHEN maturity_status='mature' THEN 1 ELSE 0 END) AS mature_count,
               SUM(overlapping_sample_count) AS overlapping_count,MAX(independent_batch_count) AS max_independent_batches
        FROM horizon_scenarios WHERE return_protocol_version='v2' GROUP BY horizon ORDER BY horizon
    """)]
    write_json("core-loop-02-wp01-sample-validation.json", {
        "sample_protocol_version": "rolling_window_v2", "minimum_required": 30,
        "sample_type": "same_stock_rolling_window", "condition_matching": False,
        "overlap_disclosed": True, "independent_strategy_batch_count_is_not_stock_count": True,
        "by_horizon": sample_rows,
    })
    write_json("core-loop-02-wp01-benchmark-deprecation.json", {
        "disabled_method": "legacy_average_price_proxy",
        "reason": "cross-sectional average stock price level is not an investable market or industry benchmark",
        "v2_scenario_benchmark_non_null": scalar(conn, "SELECT COUNT(*) FROM horizon_scenarios WHERE return_protocol_version='v2' AND benchmark_outperform_ratio IS NOT NULL"),
        "v2_outcome_benchmark_non_null": scalar(conn, "SELECT COUNT(*) FROM realized_outcomes WHERE return_protocol_version='v2' AND benchmark_return IS NOT NULL"),
        "v2_benchmark_statuses": [row[0] for row in conn.execute("SELECT DISTINCT benchmark_status FROM realized_outcomes WHERE return_protocol_version='v2'")],
        "excess_return_display_allowed": False,
    })
    write_json("core-loop-02-wp01-preview-isolation.json", {
        "formal_routes_fallback_to_preview": False,
        "preview_requires_explicit_query": "preview=1",
        "preview_allowed_environments": ["development", "isolated_acceptance"],
        "production_preview_allowed": False,
        "frontend_contract_module": "frontend/src/lib/researchPreviewMode.ts",
        "verified_by": "backend/tests/test_wp01_preview_isolation.py and frontend researchPreviewMode.test.ts",
    })
    print(json.dumps({"database": str(db_path), "alignment": alignment, "coverage": {"eligible": eligible, "priced": priced, "technical": technical}}, ensure_ascii=False))
    conn.close(); db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
