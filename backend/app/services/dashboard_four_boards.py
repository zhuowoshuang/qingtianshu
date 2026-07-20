from __future__ import annotations

import math
import re
from collections import defaultdict
from datetime import date, datetime
from statistics import median
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.services.dashboard_cockpit import build_observation_explanation

BOARD_ORDER = ["sh_main", "sz_main", "star", "chinext"]
BOARD_META = {
    "sh_main": {"name": "上证主板", "color": "#3b82f6", "prefixes": ("600", "601", "603", "605")},
    "sz_main": {"name": "深证主板", "color": "#22c55e", "prefixes": ("000", "001", "002", "003", "004")},
    "star": {"name": "科创板", "color": "#a855f7", "prefixes": ("688",)},
    "chinext": {"name": "创业板", "color": "#f97316", "prefixes": ("300", "301")},
}
OBSERVATION_LABELS = {
    "BUY": "高关注观察",
    "ADD": "增强观察",
    "WATCH": "重点观察",
    "REDUCE": "风险升高",
    "SELL": "风险回避观察",
    "DATA_INSUFFICIENT": "数据质量受限",
}
INDUSTRY_PREFIX_RE = re.compile(r"^[A-Z]+\d+")


def _safe_round(value: float | None, digits: int = 2) -> float | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return round(value, digits)


def _median(values: list[float]) -> float | None:
    cleaned = [value for value in values if value is not None]
    if not cleaned:
        return None
    return float(median(cleaned))


def _classify_board(symbol: str | None) -> str | None:
    if not symbol or not symbol.isdigit():
        return None
    for board_key in BOARD_ORDER:
        if symbol.startswith(BOARD_META[board_key]["prefixes"]):
            return board_key
    return None


def _normalize_industry_name(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = INDUSTRY_PREFIX_RE.sub("", value).strip()
    return cleaned or value.strip()


def _rank_scores(values_by_key: dict[str, float | None], *, higher_is_better: bool = True) -> dict[str, float]:
    present = [(key, value) for key, value in values_by_key.items() if value is not None]
    if not present:
        return {key: 0.0 for key in values_by_key}
    present.sort(key=lambda item: item[1], reverse=higher_is_better)
    if len(present) == 1:
        only_key = present[0][0]
        return {key: 100.0 if key == only_key else 0.0 for key in values_by_key}
    denominator = len(present) - 1
    ranked: dict[str, float] = {}
    for index, (key, _value) in enumerate(present):
        ranked[key] = round(100 * (1 - index / denominator), 2)
    for key, value in values_by_key.items():
        if key not in ranked:
            ranked[key] = 0.0 if value is None else ranked[key]
    return ranked


def _label_market_temperature(score: float) -> str:
    if score >= 72:
        return "偏强"
    if score >= 58:
        return "中性偏强"
    if score >= 45:
        return "中性"
    if score >= 32:
        return "修复"
    return "偏冷"


def _label_board_sentiment(money_score: float, avg_change: float | None, up_ratio: float) -> str:
    if money_score >= 72 and (avg_change or 0) > 0:
        return "偏强"
    if (avg_change or 0) > 0 and up_ratio < 0.5:
        return "修复"
    if money_score >= 42:
        return "中性"
    return "偏冷"


def _parse_reason_parts(reason_summary: str | None) -> tuple[str | None, str | None]:
    if not reason_summary:
        return None, None
    if "|" in reason_summary:
        left, right = reason_summary.split("|", 1)
        return left.strip() or None, right.strip() or None
    return reason_summary.strip() or None, None


def _latest_complete_price_date(db: Session) -> date | None:
    rows = db.execute(
        text(
            """
            SELECT dp.trade_date, COUNT(DISTINCT dp.stock_id) AS row_count
            FROM daily_prices dp
            JOIN stocks s ON s.id = dp.stock_id
            WHERE s.market = 'A_SHARE'
              AND s.status = 'ACTIVE'
            GROUP BY dp.trade_date
            ORDER BY dp.trade_date DESC
            LIMIT 12
            """
        )
    ).mappings().all()
    if not rows:
        return None
    max_count = max(row["row_count"] for row in rows)
    threshold = max(1, math.floor(max_count * 0.9))
    for row in rows:
        if row["row_count"] >= threshold:
            return date.fromisoformat(row["trade_date"])
    return date.fromisoformat(rows[0]["trade_date"])


def _latest_valuation_date(db: Session) -> date | None:
    if not inspect(db.get_bind()).has_table("valuation_snapshots_staging_v2"):
        return None
    value = db.execute(
        text("SELECT MAX(trade_date) FROM valuation_snapshots_staging_v2 WHERE market = 'A'")
    ).scalar()
    return date.fromisoformat(value) if value else None


def _latest_score_date(db: Session) -> date | None:
    value = db.execute(
        text("SELECT MAX(score_date) FROM stock_scores WHERE score_source = 'real_calculated'")
    ).scalar()
    return date.fromisoformat(value) if value else None


def _build_board_series(db: Session, price_as_of: date, limit: int = 12) -> dict[str, list[dict[str, Any]]]:
    rows = db.execute(
        text(
            """
            WITH recent_dates AS (
                SELECT trade_date
                FROM daily_prices
                WHERE trade_date <= :price_as_of
                GROUP BY trade_date
                ORDER BY trade_date DESC
                LIMIT :window_size
            ),
            lagged_prices AS (
                SELECT
                    s.symbol,
                    dp.trade_date,
                    dp.close,
                    LAG(dp.close) OVER (PARTITION BY dp.stock_id ORDER BY dp.trade_date) AS prev_close
                FROM daily_prices dp
                JOIN stocks s ON s.id = dp.stock_id
                WHERE s.market = 'A_SHARE'
                  AND s.status = 'ACTIVE'
                  AND dp.trade_date IN (SELECT trade_date FROM recent_dates)
            )
            SELECT symbol, trade_date, close, prev_close
            FROM lagged_prices
            ORDER BY trade_date ASC, symbol ASC
            """
        ),
        {"price_as_of": price_as_of.isoformat(), "window_size": limit + 1},
    ).mappings().all()

    grouped: dict[str, dict[str, list[float]]] = {board_key: defaultdict(list) for board_key in BOARD_ORDER}
    for row in rows:
        board_key = _classify_board(row["symbol"])
        prev_close = row["prev_close"]
        close = row["close"]
        if board_key is None or prev_close in (None, 0) or close in (None, 0):
            continue
        grouped[board_key][row["trade_date"]].append((close - prev_close) / prev_close * 100)

    output: dict[str, list[dict[str, Any]]] = {}
    for board_key in BOARD_ORDER:
        series: list[dict[str, Any]] = []
        for trade_date, values in sorted(grouped[board_key].items()):
            if not values:
                continue
            series.append(
                {
                    "date": trade_date,
                    "value": round(sum(values) / len(values), 2),
                }
            )
        output[board_key] = series[-limit:]
    return output


def _fetch_snapshot_rows(db: Session, price_as_of: date) -> list[dict[str, Any]]:
    inspector = inspect(db.get_bind())
    has_valuation = inspector.has_table("valuation_snapshots_staging_v2")
    has_industry_snapshot = inspector.has_table("stock_industry_snapshots")
    valuation_cte = """
            , latest_valuations AS (
                SELECT vs.*
                FROM valuation_snapshots_staging_v2 vs
                JOIN (
                    SELECT code, MAX(trade_date) AS latest_trade_date
                    FROM valuation_snapshots_staging_v2
                    WHERE market = 'A'
                    GROUP BY code
                ) latest
                  ON latest.code = vs.code
                 AND latest.latest_trade_date = vs.trade_date
                WHERE vs.market = 'A'
            )
    """ if has_valuation else ""
    industry_cte = """
            , latest_industries AS (
                SELECT sis.*
                FROM stock_industry_snapshots sis
                JOIN (
                    SELECT symbol, MAX(id) AS latest_id
                    FROM stock_industry_snapshots
                    GROUP BY symbol
                ) latest
                  ON latest.symbol = sis.symbol
                 AND latest.latest_id = sis.id
            )
    """ if has_industry_snapshot else ""
    valuation_columns = (
        "lv.pe_ratio, lv.pb_ratio, lv.trade_date AS valuation_trade_date,"
        if has_valuation
        else "NULL AS pe_ratio, NULL AS pb_ratio, NULL AS valuation_trade_date,"
    )
    industry_columns = (
        "li.industry AS snapshot_industry, li.as_of_date AS industry_as_of,"
        if has_industry_snapshot
        else "NULL AS snapshot_industry, NULL AS industry_as_of,"
    )
    valuation_join = "LEFT JOIN latest_valuations lv ON lv.code = s.symbol" if has_valuation else ""
    industry_join = "LEFT JOIN latest_industries li ON li.symbol = s.symbol" if has_industry_snapshot else ""
    rows = db.execute(
        text(
            f"""
            WITH latest_score_dates AS (
                SELECT stock_id, MAX(score_date) AS latest_score_date
                FROM stock_scores
                WHERE score_source = 'real_calculated'
                GROUP BY stock_id
            ),
            latest_scores AS (
                SELECT ss.*
                FROM stock_scores ss
                JOIN latest_score_dates lsd
                  ON lsd.stock_id = ss.stock_id
                 AND lsd.latest_score_date = ss.score_date
                WHERE ss.score_source = 'real_calculated'
                  AND ss.id = (
                    SELECT MAX(inner_ss.id)
                    FROM stock_scores inner_ss
                    WHERE inner_ss.stock_id = ss.stock_id
                      AND inner_ss.score_date = ss.score_date
                      AND inner_ss.score_source = 'real_calculated'
                  )
            )
            {valuation_cte}
            {industry_cte}
            SELECT
                s.id AS stock_id,
                s.symbol,
                s.name,
                s.industry AS stock_industry,
                s.sector AS stock_sector,
                dp.trade_date,
                dp.close,
                dp.turnover_rate,
                prev.close AS prev_close,
                {valuation_columns}
                {industry_columns}
                ls.total_score,
                ls.rating,
                ls.score_date,
                ls.reason_summary
            FROM stocks s
            LEFT JOIN daily_prices dp
              ON dp.stock_id = s.id
             AND dp.trade_date = :price_as_of
            LEFT JOIN daily_prices prev
              ON prev.stock_id = s.id
             AND prev.trade_date = (
                SELECT MAX(prev_dp.trade_date)
                FROM daily_prices prev_dp
                WHERE prev_dp.stock_id = s.id
                  AND prev_dp.trade_date < :price_as_of
                  AND prev_dp.close IS NOT NULL
              )
            {valuation_join}
            {industry_join}
            LEFT JOIN latest_scores ls
              ON ls.stock_id = s.id
            WHERE s.market = 'A_SHARE'
              AND s.status = 'ACTIVE'
            ORDER BY s.symbol ASC
            """
        ),
        {"price_as_of": price_as_of.isoformat()},
    ).mappings().all()
    return [dict(row) for row in rows]


def _build_priority_item(row: dict[str, Any], board_key: str, price_as_of: date) -> dict[str, Any]:
    observation_reason, risk_summary = _parse_reason_parts(row.get("reason_summary"))
    explanation = build_observation_explanation(
        type(
            "ScoreProxy",
            (),
            {
                "total_score": row.get("total_score"),
                "reason_summary": row.get("reason_summary"),
                "rating": row.get("rating"),
            },
        )(),
        None,
        OBSERVATION_LABELS.get(row.get("rating")),
    )
    industry_name = _normalize_industry_name(row.get("snapshot_industry")) or row.get("stock_industry")
    observation_label = OBSERVATION_LABELS.get(row.get("rating"), "重点观察")
    return {
        "symbol": row["symbol"],
        "name": row["name"],
        "score": _safe_round(row.get("total_score"), 0),
        "observationLabel": observation_label,
        "industry": industry_name,
        "reasonSummary": observation_reason or explanation.get("observationReason"),
        "riskSummary": risk_summary or explanation.get("riskReminder"),
        "priceAsOf": price_as_of.isoformat(),
        "scoreDateLabel": f"评分批次日期 {row['score_date']}" if row.get("score_date") else None,
        "boardKey": board_key,
    }


def _derive_strategy_summary(
    boards: list[dict[str, Any]],
    market_temperature_score: float,
    market_temperature_label: str,
    breadth: dict[str, int],
) -> dict[str, Any]:
    strongest = max(boards, key=lambda item: item["moneyEffectScore"])
    weakest = min(boards, key=lambda item: item["moneyEffectScore"])
    neutral_count = sum(1 for item in boards if item["sentimentLabel"] == "中性")
    spread = strongest["moneyEffectScore"] - weakest["moneyEffectScore"]
    market_view = (
        f"四大板块当前处于{market_temperature_label}区间，"
        f"{strongest['boardName']}相对更强，{weakest['boardName']}相对偏弱。"
    )
    core_summary = (
        f"四板块范围内上涨 {breadth['upCount']} 只，下跌 {breadth['downCount']} 只。"
        f"板块分化{'明显' if spread >= 30 else '可控'}，"
        f"活跃度领先的是{max(boards, key=lambda item: item['activityScore'])['boardName']}。"
    )
    risk_hint = (
        f"当前估值压力最高的是{max(boards, key=lambda item: item['valuationPressureScore'])['boardName']}，"
        f"该指标为横向相对分，分数越高代表压力越高。"
    )
    return {
        "marketView": market_view,
        "coreSummary": core_summary,
        "riskHint": risk_hint,
        "strongestBoard": strongest["boardName"],
        "weakestBoard": weakest["boardName"],
        "neutralBoardsCount": neutral_count,
        "marketTemperatureScore": round(market_temperature_score, 2),
        "marketTemperatureLabel": market_temperature_label,
        "breadth": breadth,
    }


def get_dashboard_four_boards(db: Session) -> dict[str, Any]:
    price_as_of = _latest_complete_price_date(db)
    if price_as_of is None:
        raise RuntimeError("No daily price snapshot available for four-board dashboard.")

    valuation_as_of = _latest_valuation_date(db)
    score_as_of = _latest_score_date(db)
    snapshot_rows = _fetch_snapshot_rows(db, price_as_of)
    board_series = _build_board_series(db, price_as_of)

    board_records: dict[str, list[dict[str, Any]]] = {board_key: [] for board_key in BOARD_ORDER}
    for row in snapshot_rows:
        board_key = _classify_board(row["symbol"])
        if board_key is None:
            continue
        board_records[board_key].append(row)

    board_stock_counts = {key: len(records) for key, records in board_records.items()}
    raw_metrics: dict[str, dict[str, float | None]] = {
        "up_ratio": {},
        "avg_change": {},
        "median_change": {},
        "turnover_rate_median": {},
        "price_coverage": {},
        "pe_median": {},
    }

    board_rows: list[dict[str, Any]] = []
    priority_by_board: dict[str, list[dict[str, Any]]] = {}
    for board_key in BOARD_ORDER:
        rows = board_records[board_key]
        valid_prices = [row for row in rows if row.get("close") not in (None, 0)]
        change_rows: list[tuple[dict[str, Any], float]] = []
        turnover_values: list[float] = []
        pe_values: list[float] = []
        pb_values: list[float] = []

        up_count = 0
        down_count = 0
        flat_count = 0
        priority_candidates: list[dict[str, Any]] = []

        for row in rows:
            prev_close = row.get("prev_close")
            close = row.get("close")
            if row.get("turnover_rate") not in (None, 0):
                turnover_values.append(float(row["turnover_rate"]))
            if row.get("pe_ratio") not in (None, 0):
                pe_values.append(float(row["pe_ratio"]))
            if row.get("pb_ratio") not in (None, 0):
                pb_values.append(float(row["pb_ratio"]))
            if prev_close in (None, 0) or close in (None, 0):
                continue
            change_pct = (float(close) - float(prev_close)) / float(prev_close) * 100
            change_rows.append((row, change_pct))
            if change_pct > 0:
                up_count += 1
            elif change_pct < 0:
                down_count += 1
            else:
                flat_count += 1

            name = str(row.get("name") or "")
            if (
                row.get("total_score") is not None
                and row.get("rating") != "DATA_INSUFFICIENT"
                and "ST" not in name.upper()
                and "退" not in name
            ):
                priority_candidates.append(row)

        valid_change_count = len(change_rows)
        no_data_count = max(board_stock_counts[board_key] - valid_change_count, 0)
        change_values = [change_pct for _row, change_pct in change_rows]
        equal_weight_change_pct = _safe_round(sum(change_values) / len(change_values), 2) if change_values else None
        median_change_pct = _safe_round(_median(change_values), 2)
        turnover_rate_median = _safe_round(_median(turnover_values), 2)
        pe_median = _safe_round(_median(pe_values), 2)
        pb_median = _safe_round(_median(pb_values), 2)
        up_ratio = round(up_count / valid_change_count, 4) if valid_change_count else 0.0
        price_coverage = round(valid_change_count / board_stock_counts[board_key], 4) if board_stock_counts[board_key] else 0.0

        raw_metrics["up_ratio"][board_key] = up_ratio
        raw_metrics["avg_change"][board_key] = equal_weight_change_pct
        raw_metrics["median_change"][board_key] = median_change_pct
        raw_metrics["turnover_rate_median"][board_key] = turnover_rate_median
        raw_metrics["price_coverage"][board_key] = price_coverage
        raw_metrics["pe_median"][board_key] = pe_median

        priority_candidates.sort(
            key=lambda item: (
                float(item["total_score"] or 0),
                str(item["score_date"] or ""),
                item["symbol"],
            ),
            reverse=True,
        )
        priority_by_board[board_key] = [
            _build_priority_item(item, board_key, price_as_of) for item in priority_candidates[:3]
        ]

        board_rows.append(
            {
                "boardKey": board_key,
                "boardName": BOARD_META[board_key]["name"],
                "color": BOARD_META[board_key]["color"],
                "stockCount": board_stock_counts[board_key],
                "validPriceCount": len(valid_prices),
                "upCount": up_count,
                "downCount": down_count,
                "flatCount": flat_count,
                "noDataCount": no_data_count,
                "upRatio": round(up_ratio, 4),
                "equalWeightChangePct": equal_weight_change_pct,
                "medianChangePct": median_change_pct,
                "turnoverRateMedian": turnover_rate_median,
                "peMedian": pe_median,
                "pbMedian": pb_median,
                "miniSeries": board_series.get(board_key, []),
                "topPriority": priority_by_board[board_key],
            }
        )

    rank_up_ratio = _rank_scores(raw_metrics["up_ratio"])
    rank_avg_change = _rank_scores(raw_metrics["avg_change"])
    rank_median_change = _rank_scores(raw_metrics["median_change"])
    rank_turnover = _rank_scores(raw_metrics["turnover_rate_median"])
    rank_coverage = _rank_scores(raw_metrics["price_coverage"])
    rank_pe_pressure = _rank_scores(raw_metrics["pe_median"])

    for board in board_rows:
        board_key = board["boardKey"]
        money_effect = round(
            0.5 * rank_up_ratio[board_key]
            + 0.3 * rank_median_change[board_key]
            + 0.2 * rank_avg_change[board_key],
            2,
        )
        activity_score = round(rank_turnover[board_key], 2)
        heat_score = round(
            0.4 * rank_up_ratio[board_key]
            + 0.35 * activity_score
            + 0.25 * rank_coverage[board_key],
            2,
        )
        valuation_pressure = round(rank_pe_pressure[board_key], 2)
        board["moneyEffectScore"] = money_effect
        board["activityScore"] = activity_score
        board["heatScore"] = heat_score
        board["valuationPressureScore"] = valuation_pressure
        board["sentimentLabel"] = _label_board_sentiment(
            money_effect,
            board.get("equalWeightChangePct"),
            board.get("upRatio", 0),
        )

    breadth = {
        "upCount": sum(board["upCount"] for board in board_rows),
        "downCount": sum(board["downCount"] for board in board_rows),
        "flatCount": sum(board["flatCount"] for board in board_rows),
        "noDataCount": sum(board["noDataCount"] for board in board_rows),
    }
    breadth["totalCount"] = sum(board["stockCount"] for board in board_rows)
    breadth["chartSegments"] = [
        {"key": "up", "label": "上涨", "value": breadth["upCount"], "color": "#ef4444"},
        {"key": "down", "label": "下跌", "value": breadth["downCount"], "color": "#22c55e"},
        {"key": "flat", "label": "平盘", "value": breadth["flatCount"], "color": "#94a3b8"},
        {"key": "noData", "label": "无前收", "value": breadth["noDataCount"], "color": "#cbd5e1"},
    ]

    market_temperature_score = (
        0.35 * sum(board["heatScore"] for board in board_rows) / len(board_rows)
        + 0.35 * sum(board["moneyEffectScore"] for board in board_rows) / len(board_rows)
        + 0.2 * sum(board["activityScore"] for board in board_rows) / len(board_rows)
        + 0.1 * (100 - sum(board["valuationPressureScore"] for board in board_rows) / len(board_rows))
    )
    market_temperature_label = _label_market_temperature(market_temperature_score)

    industry_groups: dict[str, list[float]] = defaultdict(list)
    industry_up_counts: dict[str, int] = defaultdict(int)
    for row in snapshot_rows:
        board_key = _classify_board(row["symbol"])
        if board_key is None:
            continue
        prev_close = row.get("prev_close")
        close = row.get("close")
        if prev_close in (None, 0) or close in (None, 0):
            continue
        industry_name = _normalize_industry_name(row.get("snapshot_industry")) or row.get("stock_industry")
        if not industry_name:
            continue
        change_pct = (float(close) - float(prev_close)) / float(prev_close) * 100
        industry_groups[industry_name].append(change_pct)
        if change_pct > 0:
            industry_up_counts[industry_name] += 1

    industry_rows = []
    for name, values in industry_groups.items():
        if len(values) < 10:
            continue
        industry_rows.append(
            {
                "industryName": name,
                "sampleCount": len(values),
                "medianChangePct": _safe_round(_median(values), 2),
                "equalWeightChangePct": _safe_round(sum(values) / len(values), 2),
                "upRatio": round(industry_up_counts[name] / len(values), 4),
            }
        )
    industry_rows.sort(
        key=lambda item: (item["medianChangePct"] or -999, item["equalWeightChangePct"] or -999),
        reverse=True,
    )
    top_industries = industry_rows[:6]
    industry_heat_ranks = _rank_scores({item["industryName"]: item["equalWeightChangePct"] for item in top_industries})
    for item in top_industries:
        item["heatScore"] = round(industry_heat_ranks[item["industryName"]], 2)

    highest_pe_board = max(board_rows, key=lambda item: item["peMedian"] if item["peMedian"] is not None else -1)
    lowest_pe_board = min(board_rows, key=lambda item: item["peMedian"] if item["peMedian"] is not None else 10**9)
    highest_turnover_board = max(board_rows, key=lambda item: item["turnoverRateMedian"] if item["turnoverRateMedian"] is not None else -1)
    lowest_turnover_board = min(board_rows, key=lambda item: item["turnoverRateMedian"] if item["turnoverRateMedian"] is not None else 10**9)
    most_rising_board = max(board_rows, key=lambda item: item["upRatio"])
    most_pressure_board = max(board_rows, key=lambda item: item["valuationPressureScore"])
    valuation_available = valuation_as_of is not None and any(board["peMedian"] is not None for board in board_rows)
    valuation_and_activity = {
        "highestPEBoard": highest_pe_board["boardName"] if valuation_available else "暂不可用",
        "lowestPEBoard": lowest_pe_board["boardName"] if valuation_available else "暂不可用",
        "highestTurnoverBoard": highest_turnover_board["boardName"],
        "lowestTurnoverBoard": lowest_turnover_board["boardName"],
        "mostRisingBoard": most_rising_board["boardName"],
        "mostFallingPressureBoard": most_pressure_board["boardName"] if valuation_available else "暂不可用",
        "marketTemperatureScore": round(market_temperature_score, 2),
        "marketTemperatureLabel": market_temperature_label,
        "shortNote": (
            f"{lowest_pe_board['boardName']}当前横向估值相对更低，"
            f"{highest_turnover_board['boardName']}在换手率维度更活跃。"
        ) if valuation_available else f"估值快照暂不可用；{highest_turnover_board['boardName']}在当前换手率样本中相对更活跃。",
    }

    comparison = {
        "dimensions": [
            {"key": "heatScore", "label": "热度"},
            {"key": "moneyEffectScore", "label": "赚钱效应"},
            {"key": "activityScore", "label": "交易活跃度"},
            {"key": "valuationPressureScore", "label": "估值压力"},
        ],
        "boards": board_rows,
        "marketTemperature": {
            "marketTemperatureScore": round(market_temperature_score, 2),
            "marketTemperatureLabel": market_temperature_label,
            "calculationNote": "数值为四大板块横向相对分，估值压力分越高代表压力越高。",
        },
    }

    strategy_summary = _derive_strategy_summary(
        board_rows,
        market_temperature_score,
        market_temperature_label,
        breadth,
    )

    total_stock_count = sum(board["stockCount"] for board in board_rows)
    price_coverage = round(sum(board["validPriceCount"] for board in board_rows) / total_stock_count, 4) if total_stock_count else 0
    valuation_coverage = round(
        sum(1 for row in snapshot_rows if _classify_board(row["symbol"]) and row.get("pe_ratio") not in (None, 0))
        / total_stock_count,
        4,
    ) if total_stock_count else 0
    score_coverage = round(
        sum(1 for row in snapshot_rows if _classify_board(row["symbol"]) and row.get("total_score") is not None)
        / total_stock_count,
        4,
    ) if total_stock_count else 0
    industry_coverage = round(
        sum(1 for row in snapshot_rows if _classify_board(row["symbol"]) and (_normalize_industry_name(row.get("snapshot_industry")) or row.get("stock_industry")))
        / total_stock_count,
        4,
    ) if total_stock_count else 0

    notes = [
        "页面未使用指数点位，四张卡均为板块内股票聚合结果。",
        "涨跌口径使用单只股票当日 close 对上一有效交易日 close，不使用 pre_close / close>open。",
        "成交额字段不可用，页面以 turnover_rate 中位数替代交易活跃度。",
        "PE/PB 来自 valuation_snapshots_staging_v2；该数据域缺失时估值指标标记为暂不可用，不以零值补齐。",
        "右侧模块使用“估值与活跃度观察”替代北向资金、两融、主力资金等不可用字段。",
    ]
    warnings = []
    if not valuation_available:
        warnings.append("估值快照表或有效估值数据暂不可用，估值相关观察已降级。")
    if valuation_as_of and valuation_as_of != price_as_of:
        warnings.append("估值日期与行情日期不一致，页面已分开展示。")
    if score_as_of and score_as_of > price_as_of:
        warnings.append("scoreAsOf 为业务评分批次日期，可能晚于行情日，不视为未来数据污染。")
    cross_date = bool(
        (valuation_as_of and valuation_as_of != price_as_of)
        or (score_as_of and score_as_of != price_as_of)
    )
    readiness = "cross_date" if cross_date else "ready" if price_coverage >= 0.8 and industry_coverage >= 0.9 and valuation_available else "partial_ready"
    data_status = "ready" if readiness == "ready" else "partial"

    return {
        "meta": {
            "priceAsOf": price_as_of.isoformat(),
            "valuationAsOf": valuation_as_of.isoformat() if valuation_as_of else None,
            "generatedAt": datetime.now().isoformat(timespec="seconds"),
            "scoringAsOf": score_as_of.isoformat() if score_as_of else None,
            "dataStatus": data_status,
            "readiness": readiness,
            "batchId": f"score-{score_as_of}" if score_as_of else None,
            "methodVersion": "four_boards_v1",
            "notes": notes,
        },
        "boards": board_rows,
        "comparison": comparison,
        "strategySummary": strategy_summary,
        "industrySentiment": top_industries,
        "marketBreadth": breadth,
        "valuationAndActivity": valuation_and_activity,
        "priorityByBoard": priority_by_board,
        "dataQuality": {
            "priceCoverage": price_coverage,
            "valuationCoverage": valuation_coverage,
            "scoreCoverage": score_coverage,
            "industryCoverage": industry_coverage,
            "crossDate": cross_date,
            "readiness": readiness,
            "coverageDefinitions": {
                "price": {"numerator": sum(board["validPriceCount"] for board in board_rows), "denominator": total_stock_count, "asOf": price_as_of.isoformat()},
                "valuation": {"numerator": sum(1 for row in snapshot_rows if _classify_board(row["symbol"]) and row.get("pe_ratio") not in (None, 0)), "denominator": total_stock_count, "asOf": valuation_as_of.isoformat() if valuation_as_of else None},
                "score": {"numerator": sum(1 for row in snapshot_rows if _classify_board(row["symbol"]) and row.get("total_score") is not None), "denominator": total_stock_count, "asOf": score_as_of.isoformat() if score_as_of else None},
                "industry": {"numerator": sum(1 for row in snapshot_rows if _classify_board(row["symbol"]) and (_normalize_industry_name(row.get("snapshot_industry")) or row.get("stock_industry"))), "denominator": total_stock_count, "asOf": price_as_of.isoformat()},
            },
            "note": "覆盖率以四大板块股票池为口径；估值压力为横向相对分。",
            "warnings": warnings,
        },
    }
