from app.services import free_data_source
from app.services.data_provider.lineage import build_cache_lineage
from app.services.data_provider.types import StockQuote


def test_newer_database_quote_replaces_stale_cached_quote(monkeypatch):
    cached = StockQuote(code="300750", name="宁德时代", latestPrice=372.49, updatedAt="20260707", sourceStatus="stale_cache")
    persisted = StockQuote(code="300750", name="宁德时代", latestPrice=373.0, close=373.0, updatedAt="2026-07-15", sourceStatus="local_database")
    monkeypatch.setattr(free_data_source.database_market_provider, "get_database_quote", lambda _code: persisted)

    selected, lineage = free_data_source._prefer_fresher_database_quote(
        "300750", cached, build_cache_lineage("tushare", "stale_cache", is_stale=True),
    )

    assert selected is persisted
    assert selected.latestPrice == 373.0
    assert selected.updatedAt == "2026-07-15"
    assert lineage.sourceStatus == "local_database"


def test_same_date_external_quote_is_not_overwritten(monkeypatch):
    live = StockQuote(code="300750", latestPrice=374.0, updatedAt="2026-07-15", sourceStatus="tushare_live")
    persisted = StockQuote(code="300750", latestPrice=373.0, updatedAt="2026-07-15", sourceStatus="local_database")
    monkeypatch.setattr(free_data_source.database_market_provider, "get_database_quote", lambda _code: persisted)
    original_lineage = build_cache_lineage("tushare", "tushare_cache", is_stale=False)

    selected, lineage = free_data_source._prefer_fresher_database_quote("300750", live, original_lineage)

    assert selected is live
    assert lineage is original_lineage
