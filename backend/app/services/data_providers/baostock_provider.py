"""
BaoStock 免费数据源 Provider
提供：股票基础信息、行业分类、K线+PE/PB、财务数据、指数行情
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

logger = logging.getLogger(__name__)


def _to_bs_code(symbol: str) -> str:
    """转换为 BaoStock 格式：600519 -> sh.600519"""
    symbol = symbol.strip()
    if "." in symbol:
        return symbol
    if symbol.startswith(("6", "5", "9")):
        return f"sh.{symbol}"
    return f"sz.{symbol}"


def _from_bs_code(bs_code: str) -> str:
    """从 BaoStock 格式转回：sh.600519 -> 600519"""
    return bs_code.split(".")[-1] if "." in bs_code else bs_code


def _safe_float(val) -> Optional[float]:
    if val is None or val == "" or val == "-":
        return None
    try:
        v = float(val)
        return None if v != v else v
    except (ValueError, TypeError):
        return None


@dataclass
class StockBasicSnapshot:
    symbol: str
    name: str
    ipo_date: str
    status: str
    source: str = "baostock"
    provider: str = "baostock"


@dataclass
class IndustrySnapshot:
    symbol: str
    industry: str
    industry_code: str
    source: str = "baostock"
    provider: str = "baostock"
    as_of_date: str = ""


@dataclass
class DailyPriceSnapshot:
    symbol: str
    trade_date: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float
    change_pct: float
    pe_ttm: Optional[float] = None
    pb_mrq: Optional[float] = None
    ps_ttm: Optional[float] = None
    turnover_rate: Optional[float] = None
    source: str = "baostock"
    provider: str = "baostock"


@dataclass
class ProfitSnapshot:
    symbol: str
    report_period: str
    roe: Optional[float] = None
    eps: Optional[float] = None
    gross_margin: Optional[float] = None
    net_margin: Optional[float] = None
    source: str = "baostock"
    provider: str = "baostock"


@dataclass
class GrowthSnapshot:
    symbol: str
    report_period: str
    net_profit_yoy: Optional[float] = None
    eps_yoy: Optional[float] = None
    source: str = "baostock"
    provider: str = "baostock"


@dataclass
class BalanceSnapshot:
    symbol: str
    report_period: str
    debt_to_asset: Optional[float] = None
    current_ratio: Optional[float] = None
    quick_ratio: Optional[float] = None
    source: str = "baostock"
    provider: str = "baostock"


@dataclass
class IndexSnapshot:
    index_code: str
    index_name: str
    trade_date: str
    close: float
    open: float
    high: float
    low: float
    volume: float
    amount: float
    change_pct: float
    source: str = "baostock"
    provider: str = "baostock"


class BaoStockProvider:
    """BaoStock 数据源 Provider"""

    def __init__(self):
        self._bs = None
        self._logged_in = False

    def login(self) -> bool:
        try:
            import baostock as bs
            self._bs = bs
            lg = bs.login()
            self._logged_in = lg.error_code == "0"
            if not self._logged_in:
                logger.warning(f"BaoStock login failed: {lg.error_msg}")
            return self._logged_in
        except Exception as e:
            logger.error(f"BaoStock import/login error: {e}")
            return False

    def logout(self):
        if self._bs and self._logged_in:
            try:
                self._bs.logout()
            except:
                pass
            self._logged_in = False

    def __enter__(self):
        self.login()
        return self

    def __exit__(self, *args):
        self.logout()

    def fetch_stock_basic(self) -> list[StockBasicSnapshot]:
        """获取所有 A 股基础信息"""
        if not self._logged_in:
            return []
        results = []
        try:
            rs = self._bs.query_stock_basic()
            while rs.next():
                row = rs.get_row_data()
                if row and len(row) >= 6:
                    symbol = _from_bs_code(row[0])
                    name = row[1]
                    ipo_date = row[2] if row[2] else ""
                    status = row[5] if len(row) > 5 else ""
                    results.append(StockBasicSnapshot(
                        symbol=symbol, name=name, ipo_date=ipo_date, status=status
                    ))
        except Exception as e:
            logger.error(f"BaoStock fetch_stock_basic error: {e}")
        return results

    def fetch_stock_industry(self) -> list[IndustrySnapshot]:
        """获取所有股票行业分类"""
        if not self._logged_in:
            return []
        results = []
        today = date.today().isoformat()
        try:
            rs = self._bs.query_stock_industry()
            while rs.next():
                row = rs.get_row_data()
                if row and len(row) >= 4:
                    symbol = _from_bs_code(row[1])
                    industry = row[3] if len(row) > 3 else ""
                    industry_code = row[4] if len(row) > 4 else ""
                    results.append(IndustrySnapshot(
                        symbol=symbol, industry=industry, industry_code=industry_code, as_of_date=today
                    ))
        except Exception as e:
            logger.error(f"BaoStock fetch_stock_industry error: {e}")
        return results

    def fetch_kline_with_valuation(
        self, symbols: list[str], start_date: str, end_date: str, frequency: str = "d"
    ) -> list[DailyPriceSnapshot]:
        """获取 K 线 + PE(TTM)/PB(MRQ)"""
        if not self._logged_in:
            return []
        results = []
        for symbol in symbols:
            bs_code = _to_bs_code(symbol)
            try:
                rs = self._bs.query_history_k_data_plus(
                    bs_code,
                    "date,open,high,low,close,volume,amount,pctChg,peTTM,pbMRQ,psTTM,turn",
                    start_date=start_date,
                    end_date=end_date,
                    frequency=frequency,
                    adjustflag="2",
                )
                while rs.next():
                    row = rs.get_row_data()
                    if row and len(row) >= 8:
                        close = _safe_float(row[4])
                        if close and close > 0:
                            results.append(DailyPriceSnapshot(
                                symbol=symbol,
                                trade_date=row[0],
                                open=_safe_float(row[1]) or 0,
                                high=_safe_float(row[2]) or 0,
                                low=_safe_float(row[3]) or 0,
                                close=close,
                                volume=_safe_float(row[5]) or 0,
                                amount=_safe_float(row[6]) or 0,
                                change_pct=_safe_float(row[7]) or 0,
                                pe_ttm=_safe_float(row[8]) if len(row) > 8 else None,
                                pb_mrq=_safe_float(row[9]) if len(row) > 9 else None,
                                ps_ttm=_safe_float(row[10]) if len(row) > 10 else None,
                                turnover_rate=_safe_float(row[11]) if len(row) > 11 else None,
                            ))
                time.sleep(0.1)
            except Exception as e:
                logger.debug(f"BaoStock kline {symbol}: {e}")
        return results

    def fetch_profit_data(self, symbols: list[str], year: int, quarter: int) -> list[ProfitSnapshot]:
        """获取盈利能力数据"""
        if not self._logged_in:
            return []
        results = []
        for symbol in symbols:
            bs_code = _to_bs_code(symbol)
            try:
                rs = self._bs.query_profit_data(code=bs_code, year=year, quarter=quarter)
                while rs.next():
                    row = rs.get_row_data()
                    if row and len(row) >= 5:
                        results.append(ProfitSnapshot(
                            symbol=symbol,
                            report_period=f"{year}Q{quarter}",
                            roe=_safe_float(row[3]),
                            eps=_safe_float(row[9]) if len(row) > 9 else None,
                            gross_margin=_safe_float(row[5]) if len(row) > 5 else None,
                            net_margin=_safe_float(row[4]) if len(row) > 4 else None,
                        ))
                time.sleep(0.1)
            except Exception as e:
                logger.debug(f"BaoStock profit {symbol}: {e}")
        return results

    def fetch_growth_data(self, symbols: list[str], year: int, quarter: int) -> list[GrowthSnapshot]:
        """获取成长能力数据"""
        if not self._logged_in:
            return []
        results = []
        for symbol in symbols:
            bs_code = _to_bs_code(symbol)
            try:
                rs = self._bs.query_growth_data(code=bs_code, year=year, quarter=quarter)
                while rs.next():
                    row = rs.get_row_data()
                    if row and len(row) >= 3:
                        results.append(GrowthSnapshot(
                            symbol=symbol,
                            report_period=f"{year}Q{quarter}",
                            net_profit_yoy=_safe_float(row[5]) if len(row) > 5 else None,
                            eps_yoy=_safe_float(row[6]) if len(row) > 6 else None,
                        ))
                time.sleep(0.1)
            except Exception as e:
                logger.debug(f"BaoStock growth {symbol}: {e}")
        return results

    def fetch_balance_data(self, symbols: list[str], year: int, quarter: int) -> list[BalanceSnapshot]:
        """获取偿债能力数据"""
        if not self._logged_in:
            return []
        results = []
        for symbol in symbols:
            bs_code = _to_bs_code(symbol)
            try:
                rs = self._bs.query_balance_data(code=bs_code, year=year, quarter=quarter)
                while rs.next():
                    row = rs.get_row_data()
                    if row and len(row) >= 3:
                        results.append(BalanceSnapshot(
                            symbol=symbol,
                            report_period=f"{year}Q{quarter}",
                            debt_to_asset=_safe_float(row[5]) if len(row) > 5 else None,
                            current_ratio=_safe_float(row[3]) if len(row) > 3 else None,
                            quick_ratio=_safe_float(row[4]) if len(row) > 4 else None,
                        ))
                time.sleep(0.1)
            except Exception as e:
                logger.debug(f"BaoStock balance {symbol}: {e}")
        return results

    def fetch_market_indexes(self, start_date: str, end_date: str) -> list[IndexSnapshot]:
        """获取主要指数行情"""
        if not self._logged_in:
            return []
        indexes = [
            ("sh.000001", "上证指数"),
            ("sz.399001", "深证成指"),
            ("sz.399006", "创业板指"),
            ("sh.000300", "沪深300"),
        ]
        results = []
        for bs_code, name in indexes:
            try:
                rs = self._bs.query_history_k_data_plus(
                    bs_code, "date,open,high,low,close,volume,amount,pctChg",
                    start_date=start_date, end_date=end_date, frequency="d"
                )
                while rs.next():
                    row = rs.get_row_data()
                    if row and len(row) >= 8:
                        results.append(IndexSnapshot(
                            index_code=bs_code,
                            index_name=name,
                            trade_date=row[0],
                            open=_safe_float(row[1]) or 0,
                            high=_safe_float(row[2]) or 0,
                            low=_safe_float(row[3]) or 0,
                            close=_safe_float(row[4]) or 0,
                            volume=_safe_float(row[5]) or 0,
                            amount=_safe_float(row[6]) or 0,
                            change_pct=_safe_float(row[7]) or 0,
                        ))
                time.sleep(0.3)
            except Exception as e:
                logger.debug(f"BaoStock index {bs_code}: {e}")
        return results
