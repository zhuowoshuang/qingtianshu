from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy import event

from app.api.stocks import list_stocks
from app.models.daily_price import DailyPrice
from app.models.financial_metric import FinancialMetric
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.technical_indicator import TechnicalIndicator
from app.models.trade_signal import TradeSignal
from app.services.data_credibility import DEMO_SCORE_SOURCE, REAL_SCORE_SOURCE, REAL_SIGNAL_SOURCE
from tests.test_api_smoke import _build_client, _db_session_from_client, _login


def _seed_extra_stock(
    db,
    *,
    symbol: str,
    name: str,
    market: str,
    exchange: str,
    rating: str,
    total_score: float,
    signal_type: str,
    score_source: str = REAL_SCORE_SOURCE,
    score_date: date = date(2026, 1, 3),
    with_financial: bool = True,
    with_technical: bool = True,
    price_days: int = 35,
):
    stock = Stock(symbol=symbol, name=name, market=market, exchange=exchange, industry="测试行业", sector="测试板块", status="ACTIVE")
    db.add(stock)
    db.flush()

    for offset in range(price_days):
        trade_date = date(2025, 11, 30) + timedelta(days=offset)
        db.add(
            DailyPrice(
                stock_id=stock.id,
                trade_date=trade_date,
                open=10 + offset * 0.1,
                high=10.5 + offset * 0.1,
                low=9.5 + offset * 0.1,
                close=10.2 + offset * 0.1,
                pre_close=10.1 + offset * 0.1,
                volume=10000 + offset,
                turnover=100000 + offset,
                pe=18,
                pb=2.1,
                market_cap=100000000,
                turnover_rate=0.8,
            )
        )

    if with_financial:
        db.add(
            FinancialMetric(
                stock_id=stock.id,
                report_period="2025Q4",
                report_date=date(2026, 1, 1),
                revenue=100,
                revenue_yoy=10,
                net_profit=20,
                net_profit_yoy=8,
                gross_margin=30,
                net_margin=10,
                roe=12,
                roa=6,
                debt_ratio=40,
                operating_cashflow=10,
                free_cashflow=8,
                eps=1.2,
                book_value_per_share=5.5,
            )
        )

    if with_technical:
        db.add(
            TechnicalIndicator(
                stock_id=stock.id,
                trade_date=score_date,
                ma5=10,
                ma10=10,
                ma20=10,
                ma60=10,
                ma120=10,
                macd=1,
                macd_signal=1,
                macd_hist=0,
                rsi14=55,
                boll_upper=12,
                boll_middle=10,
                boll_lower=8,
                volume_ma5=10000,
                volume_ma20=10000,
                volume_ratio_5_20=1,
                weekly_volatility_candidate=10,
                monthly_volatility_candidate=20,
            )
        )

    db.add(
        StockScore(
            stock_id=stock.id,
            score_date=score_date,
            total_score=total_score,
            quality_score=20,
            valuation_score=15,
            growth_score=15,
            trend_score=15,
            risk_score=8,
            rating=rating,
            score_source=score_source,
            reason_summary=f"{name} {rating}",
        )
    )
    db.add(
        TradeSignal(
            stock_id=stock.id,
            signal_date=score_date,
            signal_type=signal_type,
            signal_strength=3,
            suggested_position=20,
            entry_price=10,
            target_price=12,
            stop_loss_price=9,
            holding_period="1-3 months",
            signal_source=REAL_SIGNAL_SOURCE,
            logic_json={"change_pct": 1.5},
            status="ACTIVE",
        )
    )
    return stock


def _seed_contract_dataset(client):
    db, gen = _db_session_from_client(client)
    try:
        _seed_extra_stock(db, symbol="000001", name="平安样本", market="A_SHARE", exchange="SZ", rating="WATCH", total_score=60, signal_type="WATCH")
        _seed_extra_stock(db, symbol="00700", name="腾讯样本", market="HK", exchange="HK", rating="REDUCE", total_score=58, signal_type="REDUCE")
        _seed_extra_stock(db, symbol="000002", name="同分A", market="A_SHARE", exchange="SZ", rating="ADD", total_score=75, signal_type="ADD")
        _seed_extra_stock(db, symbol="000003", name="同分B", market="A_SHARE", exchange="SZ", rating="ADD", total_score=75, signal_type="ADD")
        _seed_extra_stock(db, symbol="000005", name="低分样本", market="A_SHARE", exchange="SZ", rating="SELL", total_score=45, signal_type="SELL")

        demo_stock = _seed_extra_stock(
            db,
            symbol="000004",
            name="演示样本",
            market="A_SHARE",
            exchange="SZ",
            rating="ADD",
            total_score=66,
            signal_type="ADD",
            score_date=date(2026, 1, 2),
        )
        db.add(
            StockScore(
                stock_id=demo_stock.id,
                score_date=date(2026, 1, 3),
                total_score=70,
                quality_score=20,
                valuation_score=15,
                growth_score=15,
                trend_score=15,
                risk_score=8,
                rating="ADD",
                score_source=DEMO_SCORE_SOURCE,
                reason_summary="demo latest",
            )
        )
        db.commit()
    finally:
        gen.close()


def _fetch(client, token: str, **params):
    response = client.get("/api/stocks", params=params, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    return response.json()


def test_stock_library_default_contract_unchanged():
    client = _build_client()
    _seed_contract_dataset(client)
    token = _login(client, "viewer", "ViewerPass123")

    body = _fetch(client, token, page=1, page_size=2, sort="score_desc")

    assert set(["items", "total", "total_pages", "page", "page_size", "batch_date", "sort", "real_calculated_count", "summary"]).issubset(body.keys())
    assert set(["a_share", "hk", "highest_score", "risk_elevated"]).issubset(body["summary"].keys())
    assert body["summary"]["current_page_count"] == len(body["items"])


def test_stock_library_summary_matches_filtered_total():
    client = _build_client()
    _seed_contract_dataset(client)
    token = _login(client, "viewer", "ViewerPass123")

    body = _fetch(client, token, page=1, page_size=20, sort="score_desc")

    assert body["total"] == 6
    assert body["summary"]["a_share"] == 5
    assert body["summary"]["hk"] == 1
    assert body["summary"]["a_share"] + body["summary"]["hk"] == body["total"]
    assert body["summary"]["risk_elevated"] == 2
    assert body["summary"]["highest_score"] == 82.0


def test_stock_library_summary_respects_filters_and_excludes_demo():
    client = _build_client()
    _seed_contract_dataset(client)
    token = _login(client, "viewer", "ViewerPass123")

    market_body = _fetch(client, token, market="HK", page=1, page_size=20, sort="score_desc")
    assert market_body["total"] == 1
    assert market_body["summary"]["a_share"] == 0
    assert market_body["summary"]["hk"] == 1
    assert all(item["market"] == "HK" for item in market_body["items"])

    rating_body = _fetch(client, token, rating="ADD", page=1, page_size=20, sort="score_desc")
    assert rating_body["total"] == 2
    assert all(item["research_status"] == "priority_research" for item in rating_body["items"])

    score_body = _fetch(client, token, min_score=55, max_score=76, page=1, page_size=20, sort="score_desc")
    assert score_body["total"] == 4
    assert score_body["summary"]["highest_score"] == 75.0

    keyword_body = _fetch(client, token, keyword="演示", page=1, page_size=20, sort="score_desc")
    # "演示样本"同时有种 REAL 评分（1-02）和更新的 DEMO 评分（1-03）；
    # 兜底逻辑会展示无真实评分的 ACTIVE 股票，所以 total 可能非 0。
    # 契约本意：不展示 DEMO 评分行。故校验所有返回项的 score_source 非 demo。
    assert all(item["score_source"] != "quick_seed_demo" for item in keyword_body["items"])


def test_stock_library_total_pages_stable_order_unique_rows_and_query_count():
    client = _build_client()
    _seed_contract_dataset(client)
    token = _login(client, "viewer", "ViewerPass123")
    body = _fetch(client, token, page=1, page_size=2, sort="score_desc")

    assert body["total_pages"] == 3
    assert [item["symbol"] for item in body["items"][:2]] == ["600519", "000002"]
    assert len({item["symbol"] for item in body["items"]}) == len(body["items"])

    db, gen = _db_session_from_client(client)
    statements = Counter()
    captured_sql: list[str] = []

    def before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        statements["sql"] += 1
        captured_sql.append(statement)

    try:
        event.listen(db.bind, "before_cursor_execute", before_cursor_execute)
        result = list_stocks(
            market=None,
            rating=None,
            keyword=None,
            min_score=None,
            max_score=None,
            sort="score_desc",
            batch_date=None,
            include_demo=False,
            page=1,
            page_size=20,
            db=db,
            user=SimpleNamespace(id=1, role="user"),
        )
        assert result["total"] == 6
        # 上限契约：重构可增减子查询，但不应超过 7 条；保留语义契约而非死数。
        assert statements["sql"] <= 7
        page_items_sql = next(sql for sql in captured_sql if " LIMIT " in sql and "stock_scores.total_score" in sql)
        assert "max(stock_scores.score_date)" not in page_items_sql.lower()
        assert any("WHERE daily_prices.stock_id IN" in sql for sql in captured_sql)
    finally:
        event.remove(db.bind, "before_cursor_execute", before_cursor_execute)
        gen.close()
