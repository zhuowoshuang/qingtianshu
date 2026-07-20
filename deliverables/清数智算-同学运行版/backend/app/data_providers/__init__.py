"""
DEPRECATED: use app.services.data_provider.provider_router instead.
This module is kept only for legacy scripts (commands/*, sync_eastmoney_snapshot_demo).

主业务（real_pipeline, seed, dashboard, api, free_data_source）已迁移到新 provider_router。
本 wrapper 仅向后兼容历史脚本，不应进入新业务路径。

兼容层 fetch_daily_prices / fetch_financial_metrics 转发到新 provider_router 并转 pandas DataFrame，
让旧脚本无痛迁移。
"""
import os
import logging

logger = logging.getLogger(__name__)

_provider = None


def get_provider():
    """DEPRECATED wrapper — 旧脚本兼容入口。

    主业务请用:
        from app.services.data_provider import provider_router
    """
    global _provider
    if _provider is not None:
        return _provider

    use_mock = os.environ.get("MOCK_DATA", "false").lower() in ("true", "1", "yes")

    if use_mock:
        from app.data_providers.mock_provider import MockProvider
        _provider = MockProvider()
    else:
        from app.data_providers.composite_provider import CompositeProvider
        _provider = CompositeProvider()

    return _provider


# ==================== pandas 兼容层（转发到新 provider_router） ====================

def _to_pandas_df_rows_klines(bars) -> "list[dict]":
    """KlineBar[] → dict rows（pandas DataFrame 兼容）"""
    return [
        {
            "trade_date": b.date,
            "date": b.date,
            "open": b.open,
            "high": b.high,
            "low": b.low,
            "close": b.close,
            "pre_close": None,
            "volume": b.volume or 0,
            "turnover": getattr(b, "amount", 0) or 0,
            "amount": getattr(b, "amount", 0) or 0,
            "turnover_rate": None,
            "market_cap": None,
            "pe": None,
            "pb": None,
            "dividend_yield": None,
        }
        for b in bars
    ]


def _financial_indicator_to_row(fin) -> "dict":
    """FinancialIndicator → dict row（pandas DataFrame 兼容，字段名对齐旧 provider）"""
    return {
        "report_period": getattr(fin, "report_period", "") or "",
        "revenue": None,
        "revenue_yoy": getattr(fin, "or_yoy", None),
        "net_profit": None,
        "net_profit_yoy": getattr(fin, "netprofit_yoy", None),
        "gross_margin": getattr(fin, "grossprofit_margin", None),
        "net_margin": getattr(fin, "netprofit_margin", None),
        "roe": getattr(fin, "roe", None),
        "roa": None,
        "debt_ratio": getattr(fin, "debt_to_assets", None),
        "operating_cashflow": None,
        "free_cashflow": None,
        "eps": getattr(fin, "eps", None),
        "book_value_per_share": getattr(fin, "bps", None),
        "roe_yoy": getattr(fin, "roe_yoy", None),
    }


def fetch_daily_prices_via_router(symbol: str, start, end) -> "object":
    """转发到 provider_router.get_kline 并转 pandas DataFrame。

    供 real_pipeline / seed 旧调用点无痛迁移。
    """
    try:
        import pandas as pd
    except ImportError:
        pd = None
    from app.services.data_provider import provider_router

    days = 250
    bars, _lineage = provider_router.get_kline(symbol, days=days, request_mode="prefer_live", allow_public_fallback=True)
    if not bars:
        return pd.DataFrame() if pd else []
    rows = _to_pandas_df_rows_klines(bars)
    if pd:
        df = pd.DataFrame(rows)
        if df.empty:
            return df
        # 按日期过滤 start/end
        df["trade_date"] = pd.to_datetime(df["trade_date"])
        mask = (df["trade_date"] >= pd.Timestamp(start)) & (df["trade_date"] <= pd.Timestamp(end))
        return df[mask].reset_index(drop=True)
    return [r for r in rows if start <= r["trade_date"] <= end]


def fetch_financial_metrics_via_router(symbol: str) -> "object":
    """转发到 provider_router.get_financial_indicator 并转 pandas DataFrame。

    供 real_pipeline / seed 旧调用点无痛迁移。
    """
    try:
        import pandas as pd
    except ImportError:
        pd = None
    from app.services.data_provider import provider_router

    fin, _lineage = provider_router.get_financial_indicator(symbol, request_mode="prefer_live")
    if not fin:
        return pd.DataFrame() if pd else []
    row = _financial_indicator_to_row(fin)
    if pd:
        return pd.DataFrame([row])
    return [row]
