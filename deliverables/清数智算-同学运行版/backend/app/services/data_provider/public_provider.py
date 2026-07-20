"""公开数据源：AKShare + BaoStock（带超时保护）"""
from __future__ import annotations
import logging
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from datetime import date, timedelta
from typing import Optional
from .types import StockQuote, KlineBar, SectorRankItem

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 5


def _safe_call(fn, timeout: int = TIMEOUT_SECONDS, fallback=None):
    """在线程池中执行函数，超时返回 fallback"""
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(fn)
            return future.result(timeout=timeout)
    except (FutureTimeoutError, Exception) as e:
        logger.debug(f"safe_call timeout/error: {e}")
        return fallback


def get_quote(code: str) -> Optional[StockQuote]:
    q = _safe_call(lambda: _baostock_quote(code), timeout=TIMEOUT_SECONDS)
    if q:
        return q
    return _safe_call(lambda: _akshare_quote(code), timeout=TIMEOUT_SECONDS)


def get_kline(code: str, days: int = 120) -> list[KlineBar]:
    return _safe_call(lambda: _baostock_kline(code, days), timeout=TIMEOUT_SECONDS, fallback=[])


def get_sectors() -> list[SectorRankItem]:
    return _safe_call(_akshare_sectors, timeout=TIMEOUT_SECONDS, fallback=[])


def is_available() -> bool:
    try:
        import baostock
        return True
    except ImportError:
        return False


# ── BaoStock ──────────────────────────────────────

def _baostock_quote(code: str) -> Optional[StockQuote]:
    bars = _baostock_kline(code, 5)
    if not bars:
        return None
    latest = bars[-1]
    return StockQuote(
        code=code, name="", latestPrice=latest.close,
        changePct=latest.changePct, volume=latest.volume, amount=latest.amount,
        source="baostock", sourceStatus="public_live",
    )


def _baostock_kline(code: str, days: int) -> list[KlineBar]:
    try:
        import baostock as bs
        lg = bs.login()
        if lg.error_code != '0':
            return []
        try:
            bs_code = f"sh.{code}" if code.startswith(("6", "5", "9")) else f"sz.{code}"
            end = date.today()
            start = end - timedelta(days=days + 10)
            rs = bs.query_history_k_data_plus(
                bs_code, "date,open,high,low,close,volume,amount,pctChg",
                start_date=start.strftime("%Y-%m-%d"),
                end_date=end.strftime("%Y-%m-%d"),
                frequency="d", adjustflag="2",
            )
            bars = []
            while rs.next():
                row = rs.get_row_data()
                if row and len(row) >= 8:
                    bars.append(KlineBar(
                        date=row[0],
                        open=_f(row[1]), high=_f(row[2]),
                        low=_f(row[3]), close=_f(row[4]),
                        volume=_f(row[5]), amount=_f(row[6]),
                        changePct=_f(row[7]), source="baostock",
                    ))
            return bars
        finally:
            bs.logout()
    except Exception as e:
        logger.debug(f"baostock {code}: {e}")
        return []


def _f(v) -> float:
    try:
        return float(v) if v else 0.0
    except (ValueError, TypeError):
        return 0.0


# ── AKShare ──────────────────────────────────────

def _akshare_quote(code: str) -> Optional[StockQuote]:
    try:
        import akshare as ak
        df = ak.stock_zh_a_spot_em()
        row = df[df["代码"] == code]
        if row.empty:
            return None
        r = row.iloc[0]
        return StockQuote(
            code=code, name=str(r.get("名称", "")),
            latestPrice=float(r.get("最新价", 0) or 0),
            changePct=float(r.get("涨跌幅", 0) or 0),
            volume=float(r.get("成交量", 0) or 0),
            amount=float(r.get("成交额", 0) or 0),
            sector=str(r.get("所属行业", "")),
            source="akshare", sourceStatus="public_live",
        )
    except Exception as e:
        logger.debug(f"akshare quote {code}: {e}")
        return None


def _akshare_sectors() -> list[SectorRankItem]:
    try:
        import akshare as ak
        df = ak.stock_board_industry_name_em()
        if df.empty:
            return []
        result = []
        for i, (_, r) in enumerate(df.head(30).iterrows()):
            result.append(SectorRankItem(
                rank=i + 1,
                sectorName=str(r.get("板块名称", "")),
                changePct=float(r.get("涨跌幅", 0) or 0),
                leadingStock=str(r.get("领涨股票", "")),
                source="akshare",
            ))
        return result
    except Exception as e:
        logger.debug(f"akshare sectors: {e}")
        return []
