from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Optional

from .tushare_safe_client import (
    get_proxy_configured,
    get_proxy_host,
    has_token,
    refresh_config,
    safe_call_tushare_api,
)
from .types import FinancialIndicator, KlineBar, StockProfile, StockQuote, ValuationData

logger = logging.getLogger(__name__)


def is_available() -> bool:
    return has_token()


def test_connection(force_live: bool = True) -> tuple[bool, str]:
    """测试 Tushare 连接（只检查 token 和 client 初始化，不发请求）"""
    if not has_token():
        return False, "TUSHARE_TOKEN not configured"
    # 免费账号有严格频率限制，不主动测试，依赖实际请求判断
    return True, ""


def normalize_ts_code(code: str) -> str:
    code = code.strip()
    if "." in code:
        return code
    if code.startswith(("5", "6", "9")):
        return f"{code}.SH"
    return f"{code}.SZ"


_to_ts_code = normalize_ts_code


def _safe_float(value) -> Optional[float]:
    if value in (None, "", "None"):
        return None
    try:
        result = float(value)
        if result != result:
            return None
        return result
    except (TypeError, ValueError):
        return None


def get_stock_basic(code: str, *, source_mode: str = "official", endpoint: str = "api.tushare.pro",
                    http_url_override: str = "") -> Optional[StockProfile]:
    result = safe_call_tushare_api(
        "stock_basic",
        ts_code=normalize_ts_code(code),
        fields="ts_code,name,industry,area,market,list_date,exchange",
        source_mode=source_mode, endpoint=endpoint, http_url_override=http_url_override,
    )
    if not result.ok:
        logger.warning("Tushare stock_basic failed for %s: %s", code, result.error)
        return None
    row = result.data.iloc[0]
    return StockProfile(
        code=code,
        name=str(row.get("name", "")),
        market=str(row.get("market", "")),
        exchange=str(row.get("exchange", "")),
        industry=str(row.get("industry", "")),
        area=str(row.get("area", "")),
        list_date=str(row.get("list_date", "")),
        source="tushare",
        sourceStatus="tushare_proxy_live",
    )


def get_daily_basic(code: str, *, source_mode: str = "official", endpoint: str = "api.tushare.pro",
                    http_url_override: str = "") -> Optional[ValuationData]:
    result = safe_call_tushare_api(
        "daily_basic",
        ts_code=normalize_ts_code(code),
        fields="ts_code,trade_date,pe,pe_ttm,pb,ps,ps_ttm,total_mv,circ_mv,turnover_rate,turnover_rate_f,volume_ratio,dv_ratio,dv_ttm",
        source_mode=source_mode, endpoint=endpoint, http_url_override=http_url_override,
    )
    if not result.ok:
        logger.warning("Tushare daily_basic failed for %s: %s", code, result.error)
        return None
    row = result.data.sort_values("trade_date", ascending=False).iloc[0]
    return ValuationData(
        code=code,
        pe=_safe_float(row.get("pe")),
        pe_ttm=_safe_float(row.get("pe_ttm")),
        pb=_safe_float(row.get("pb")),
        ps=_safe_float(row.get("ps")),
        ps_ttm=_safe_float(row.get("ps_ttm")),
        total_mv=_safe_float(row.get("total_mv")),
        circ_mv=_safe_float(row.get("circ_mv")),
        turnover_rate=_safe_float(row.get("turnover_rate")),
        turnover_rate_f=_safe_float(row.get("turnover_rate_f")),
        volume_ratio=_safe_float(row.get("volume_ratio")),
        dv_ratio=_safe_float(row.get("dv_ratio")),
        dv_ttm=_safe_float(row.get("dv_ttm")),
        source="tushare",
        sourceStatus="tushare_proxy_live",
    )


def get_quote(code: str) -> Optional[StockQuote]:
    """获取行情（不依赖 stock_basic，避免限流阻塞）"""
    end_date = date.today()
    start_date = end_date - timedelta(days=15)
    result = safe_call_tushare_api(
        "daily",
        ts_code=normalize_ts_code(code),
        start_date=start_date.strftime("%Y%m%d"),
        end_date=end_date.strftime("%Y%m%d"),
        fields="ts_code,trade_date,open,high,low,close,pre_close,change,pct_chg,vol,amount",
    )
    if not result.ok:
        logger.warning("Tushare daily failed for %s: %s", code, result.error)
        return None
    row = result.data.sort_values("trade_date", ascending=False).iloc[0]

    # 获取估值（独立于 stock_basic）
    valuation = get_daily_basic(code)

    # 获取 profile（从缓存读取，不触发 stock_basic）
    from ..cache import stock_cache
    cached_profile, _ = stock_cache.get("profile", code)
    name = cached_profile.get("name", "") if cached_profile else ""
    sector = cached_profile.get("industry", "") if cached_profile else ""

    return StockQuote(
        code=code,
        name=name,
        latestPrice=_safe_float(row.get("close")) or 0.0,
        changePct=_safe_float(row.get("pct_chg")) or 0.0,
        open=_safe_float(row.get("open")) or 0.0,
        high=_safe_float(row.get("high")) or 0.0,
        low=_safe_float(row.get("low")) or 0.0,
        close=_safe_float(row.get("close")) or 0.0,
        preClose=_safe_float(row.get("pre_close")) or 0.0,
        volume=_safe_float(row.get("vol")) or 0.0,
        amount=_safe_float(row.get("amount")) or 0.0,
        pe=valuation.pe if valuation else None,
        pb=valuation.pb if valuation else None,
        marketCap=valuation.total_mv if valuation else None,
        sector=sector,
        concepts=[],
        source="tushare",
        updatedAt=str(row.get("trade_date", "")),
        sourceStatus="tushare_proxy_live",
    )


def get_kline(code: str, days: int = 120) -> list[KlineBar]:
    end_date = date.today()
    start_date = end_date - timedelta(days=int(days * 1.8) + 30)
    result = safe_call_tushare_api(
        "daily",
        ts_code=normalize_ts_code(code),
        start_date=start_date.strftime("%Y%m%d"),
        end_date=end_date.strftime("%Y%m%d"),
        fields="trade_date,open,high,low,close,vol,amount,pct_chg",
    )
    if not result.ok:
        logger.warning("Tushare kline failed for %s: %s", code, result.error)
        return []
    df = result.data.sort_values("trade_date", ascending=True)
    if len(df) > days:
        df = df.tail(days)
    bars: list[KlineBar] = []
    for _, row in df.iterrows():
        bars.append(
            KlineBar(
                date=str(row.get("trade_date", "")),
                open=_safe_float(row.get("open")) or 0.0,
                high=_safe_float(row.get("high")) or 0.0,
                low=_safe_float(row.get("low")) or 0.0,
                close=_safe_float(row.get("close")) or 0.0,
                volume=_safe_float(row.get("vol")) or 0.0,
                amount=_safe_float(row.get("amount")) or 0.0,
                changePct=_safe_float(row.get("pct_chg")) or 0.0,
                source="tushare",
            )
        )
    return bars


def get_financial_indicator(code: str) -> Optional[FinancialIndicator]:
    result = safe_call_tushare_api(
        "fina_indicator",
        ts_code=normalize_ts_code(code),
        fields="ts_code,ann_date,end_date,roe,roe_yoy,grossprofit_margin,netprofit_margin,debt_to_assets,netprofit_yoy,or_yoy,eps,bps",
    )
    if not result.ok:
        logger.warning("Tushare fina_indicator failed for %s: %s", code, result.error)
        return None
    row = result.data.sort_values("end_date", ascending=False).iloc[0]
    return FinancialIndicator(
        code=code,
        report_period=str(row.get("end_date", "")),
        roe=_safe_float(row.get("roe")),
        roe_yoy=_safe_float(row.get("roe_yoy")),
        grossprofit_margin=_safe_float(row.get("grossprofit_margin")),
        netprofit_margin=_safe_float(row.get("netprofit_margin")),
        debt_to_assets=_safe_float(row.get("debt_to_assets")),
        netprofit_yoy=_safe_float(row.get("netprofit_yoy")),
        or_yoy=_safe_float(row.get("or_yoy")),
        eps=_safe_float(row.get("eps")),
        bps=_safe_float(row.get("bps")),
        source="tushare",
        sourceStatus="tushare_proxy_live",
    )


def get_industry(code: str) -> str:
    profile = get_stock_basic(code)
    return profile.industry if profile else ""


__all__ = [
    "get_daily_basic",
    "get_financial_indicator",
    "get_industry",
    "get_kline",
    "get_proxy_configured",
    "get_proxy_host",
    "get_quote",
    "get_stock_basic",
    "is_available",
    "normalize_ts_code",
    "refresh_config",
    "test_connection",
]

