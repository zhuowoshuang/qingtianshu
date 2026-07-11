"""
[DEPRECATED] 组合数据源 - 路由各方法到最优数据源
旧数据层，仅历史兼容，不作为清数智算新数据中心默认数据源。
新数据层请使用 backend/app/services/data_provider/ (Tushare + BaoStock + iFinD Skill)
"""
from datetime import date
import logging
import pandas as pd
from typing import Any, Dict

from app.data_providers.base import DataProviderBase
from app.data_providers.eastmoney_provider import EastMoneyProvider

# YahooFinanceProvider 延迟导入，避免 yfinance 的循环导入问题
_YahooFinanceProvider = None

def _get_yahoo_provider():
    global _YahooFinanceProvider
    if _YahooFinanceProvider is None:
        try:
            from app.data_providers.yahoo_provider import YahooFinanceProvider
            _YahooFinanceProvider = YahooFinanceProvider
        except ImportError as e:
            logger.warning(f"YahooFinanceProvider 不可用: {e}")
            return None
    return _YahooFinanceProvider

logger = logging.getLogger(__name__)


class CompositeProvider(DataProviderBase):
    """组合数据源 - 自动选择最优数据源"""

    def __init__(self):
        self._yahoo = None  # 延迟加载
        self.eastmoney = EastMoneyProvider()
        self._xueqiu = None

    @property
    def yahoo(self):
        """延迟加载 Yahoo 提供者"""
        if self._yahoo is None:
            yahoo_cls = _get_yahoo_provider()
            if yahoo_cls:
                self._yahoo = yahoo_cls()
        return self._yahoo

    @property
    def xueqiu(self):
        """延迟加载雪球提供者"""
        if self._xueqiu is None:
            try:
                from app.data_providers.xueqiu_provider import XueqiuProvider
                self._xueqiu = XueqiuProvider()
            except Exception as e:
                logger.warning(f"雪球提供者初始化失败: {e}")
                self._xueqiu = False  # 标记为不可用
        return self._xueqiu if self._xueqiu is not False else None

    def fetch_stock_list(self, market: str) -> pd.DataFrame:
        return self.eastmoney.fetch_stock_list(market)

    def fetch_daily_prices(self, symbol: str, start_date: date, end_date: date) -> pd.DataFrame:
        return self.eastmoney.fetch_daily_prices(symbol, start_date, end_date)

    def fetch_financial_metrics(self, symbol: str) -> pd.DataFrame:
        """财务数据: 雪球 -> Yahoo -> 东方财富"""
        # 优先雪球（覆盖 A 股+港股）
        if self.xueqiu:
            try:
                df = self.xueqiu.fetch_financial_metrics(symbol)
                if not df.empty:
                    return df
            except Exception as e:
                logger.debug(f"雪球财务数据失败 {symbol}: {e}")

        # 其次 Yahoo
        try:
            df = self.yahoo.fetch_financial_metrics(symbol)
            if not df.empty:
                return df
        except Exception as e:
            logger.debug(f"Yahoo财务数据失败 {symbol}: {e}")

        # 最后东方财富
        return self.eastmoney.fetch_financial_metrics(symbol)

    def fetch_market_index(self, market: str) -> list:
        return self.eastmoney.fetch_market_index(market)

    def fetch_news(self, symbol: str, limit: int = 10) -> list:
        """新闻: 雪球 -> Yahoo"""
        if self.xueqiu:
            try:
                news = self.xueqiu.fetch_news(symbol, limit)
                if news:
                    return news
            except Exception as e:
                logger.debug(f"雪球新闻失败 {symbol}: {e}")
        if self.yahoo:
            return self.yahoo.fetch_news(symbol, limit)
        return []

    def fetch_valuation(self, symbol: str) -> dict:
        """估值: 需求球 -> Yahoo -> 东方财富，多源裁决取中位数

        当多源对同一字段都返回非 None 但取值不同时，取中位数裁决（避免单源偶发异常值）；
        仅一源有值则直用；并记 _source_by_field 标记每字段最终取自哪个源，便于诊断。
        """
        candidates = []
        if self.xueqiu:
            candidates.append(("xueqiu", self.xueqiu))
        if self.yahoo:
            candidates.append(("yahoo", self.yahoo))
        candidates.append(("eastmoney", self.eastmoney))

        valuation_keys = ("pe", "pb", "market_cap", "dividend_yield", "float_market_cap")
        # collected[k] = {"values": [(源名, 值), ...], "chosen": 最终值, "source": 源名}
        collected: Dict[str, Dict[str, Any]] = {k: {"values": []} for k in valuation_keys}

        for name, provider in candidates:
            try:
                val = provider.fetch_valuation(symbol) or {}
            except Exception as e:
                logger.debug(f"{name}估值失败 {symbol}: {e}")
                continue
            if not val:
                continue
            for k in valuation_keys:
                v = val.get(k)
                if v is not None:
                    collected[k]["values"].append((name, v))

        # 裁决：多源有值取中位数（按源顺序稳定），单源直用；记 _source_by_field
        source_by_field: Dict[str, str] = {}
        for k in valuation_keys:
            vals = collected[k]["values"]
            if not vals:
                continue
            if len(vals) == 1:
                chosen_v, chosen_s = vals[0][1], vals[0][0]
            else:
                # 中位数裁决：偶数取中间两个的均值（按源顺序稳定，避免单源偶发异常值主导）
                sorted_vals = sorted(v for _, v in vals)
                mid = len(sorted_vals) // 2
                if len(sorted_vals) % 2 == 1:
                    chosen_v = sorted_vals[mid]
                else:
                    chosen_v = round((sorted_vals[mid - 1] + sorted_vals[mid]) / 2, 4)
                chosen_s = "median"
            result[k] = chosen_v
            source_by_field[k] = chosen_s

        if source_by_field:
            result["_source_by_field"] = source_by_field
        return result

    def fetch_reports(self, symbol: str = None, page: int = 1, page_size: int = 20) -> dict:
        return self.eastmoney.fetch_reports(symbol, page, page_size)
