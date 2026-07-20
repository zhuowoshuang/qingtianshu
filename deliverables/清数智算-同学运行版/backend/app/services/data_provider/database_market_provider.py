"""
本地数据库行情 Provider — 直接读取 daily_prices 表

职责:
  - K 线历史: 优先从 daily_prices 读取完整 OHLCV
  - Quote 补全: 用最新 daily_prices 记录填充外部 Quote 缺失的 OHLCV 字段
  - 不写数据库, 不写缓存

符号解析:
  支持 600519 / sh600519 / 600519.SH / 002415 / sz002415 / 002415.SZ / 688981 等格式
  统一解析为纯数字 symbol
"""

from __future__ import annotations

import logging
import os
import re
from typing import Optional

from sqlalchemy import text

from app.db.session import SessionLocal

from .types import KlineBar, StockQuote

logger = logging.getLogger(__name__)

# ── Symbol 解析 ──────────────────────────────────────

_SYMBOL_CLEAN_RE = re.compile(r"^(?:sh|sz|bj|hk)?(\d{5,6})(?:\.(?:SH|SZ|BJ|HK|SS|SZSE))?$", re.IGNORECASE)


def normalize_symbol(raw: str) -> str:
    """解析任意格式的股票代码为纯数字 symbol。

    >>> normalize_symbol("600519") → "600519"
    >>> normalize_symbol("sh600519") → "600519"
    >>> normalize_symbol("600519.SH") → "600519"
    >>> normalize_symbol("002415") → "002415"
    >>> normalize_symbol("sz002415") → "002415"
    >>> normalize_symbol("002415.SZ") → "002415"
    >>> normalize_symbol("688981") → "688981"
    >>> normalize_symbol("sh688981") → "688981"
    """
    if not raw:
        return ""
    raw = raw.strip()
    m = _SYMBOL_CLEAN_RE.match(raw)
    if m:
        return m.group(1)
    # 回退: 去除非数字字符 (保留纯数字)
    digits = re.sub(r"[^0-9]", "", raw)
    if 5 <= len(digits) <= 6:
        return digits
    return raw


# ── OHLCV 校验 ──────────────────────────────────────

def _is_valid_ohlc(open_v: float, high_v: float, low_v: float, close_v: float) -> bool:
    """验证 OHLC 数据是否合法"""
    if not all(isinstance(v, (int, float)) for v in [open_v, high_v, low_v, close_v]):
        return False
    if open_v <= 0 or high_v <= 0 or low_v <= 0 or close_v <= 0:
        return False
    if high_v < low_v:
        return False
    return True


# ── 数据库 K 线读取 ─────────────────────────────────

def get_database_klines(
    code: str,
    limit: int = 250,
) -> list[KlineBar]:
    """从 daily_prices 表读取历史 K 线。

    Args:
        code: 股票代码 (任意格式)
        limit: 最大返回根数

    Returns:
        按日期升序排列的 KlineBar 列表, OHLC 非法记录已过滤
    """
    symbol = normalize_symbol(code)
    if not symbol:
        logger.debug("database_market_provider: empty symbol after normalize for %s", code)
        return []

    db = SessionLocal()
    try:
        # 查 stocks 表获取 stock_id
        stock_row = db.execute(
            text("SELECT id, symbol, name FROM stocks WHERE symbol = :sym LIMIT 1"),
            {"sym": symbol},
        ).fetchone()

        if not stock_row:
            logger.debug("database_market_provider: stock %s not found in stocks table", symbol)
            return []

        stock_id = stock_row[0]
        stock_name = stock_row[2] or ""

        # 查询 daily_prices (按日期倒序取 limit, 再按升序返回)
        rows = db.execute(
            text("""
                SELECT trade_date, open, high, low, close, volume, turnover
                FROM daily_prices
                WHERE stock_id = :sid
                  AND open > 0 AND high > 0 AND low > 0 AND close > 0
                  AND high >= low
                ORDER BY trade_date DESC
                LIMIT :lim
            """),
            {"sid": stock_id, "lim": limit},
        ).fetchall()

        if not rows:
            logger.debug("database_market_provider: no valid daily_prices for %s (id=%s)", symbol, stock_id)
            return []

        bars: list[KlineBar] = []
        seen_dates: set[str] = set()

        # rows 按 trade_date DESC, 需要反转为升序
        for row in reversed(rows):
            trade_date = str(row[0])[:10]  # YYYY-MM-DD
            if trade_date in seen_dates:
                continue
            seen_dates.add(trade_date)

            open_v = float(row[1])
            high_v = float(row[2])
            low_v = float(row[3])
            close_v = float(row[4])
            volume = float(row[5]) if row[5] is not None else 0.0
            turnover = float(row[6]) if row[6] is not None else 0.0

            if not _is_valid_ohlc(open_v, high_v, low_v, close_v):
                continue

            bars.append(KlineBar(
                date=trade_date,
                open=open_v,
                high=high_v,
                low=low_v,
                close=close_v,
                volume=volume,
                amount=turnover if turnover > 0 else 0.0,
                source="local_database",
            ))

        logger.info(
            "database_market_provider: %s (%s) → %d bars (%s ~ %s)",
            symbol, stock_name, len(bars),
            bars[0].date if bars else "N/A",
            bars[-1].date if bars else "N/A",
        )
        return bars

    except Exception as exc:
        logger.warning("database_market_provider: query failed for %s: %s", code, exc)
        return []
    finally:
        db.close()


# ── 数据库 Quote 读取 ───────────────────────────────

def get_database_quote(code: str) -> Optional[StockQuote]:
    """从 daily_prices 表读取最新行情快照构造 StockQuote。

    读取最新两根有效记录, 构造:
      - latestPrice = latest.close
      - open/high/low = latest 对应值
      - preClose = previous.close
      - volume = latest.volume
      - amount = latest.turnover (如果 > 0)
      - change/changePct 由两根 close 计算

    用于外部 Quote 缺失或 OHLCV 不全时的本地补全。
    """
    symbol = normalize_symbol(code)
    if not symbol:
        return None

    db = SessionLocal()
    try:
        stock_row = db.execute(
            text("SELECT id, symbol, name FROM stocks WHERE symbol = :sym LIMIT 1"),
            {"sym": symbol},
        ).fetchone()

        if not stock_row:
            return None

        stock_id = stock_row[0]
        stock_name = stock_row[2] or ""

        # 取最新两根有效记录
        rows = db.execute(
            text("""
                SELECT trade_date, open, high, low, close, volume, turnover
                FROM daily_prices
                WHERE stock_id = :sid
                  AND open > 0 AND high > 0 AND low > 0 AND close > 0
                ORDER BY trade_date DESC
                LIMIT 2
            """),
            {"sid": stock_id},
        ).fetchall()

        if not rows:
            return None

        latest = rows[0]
        previous = rows[1] if len(rows) > 1 else None

        latest_close = float(latest[4])
        quote = StockQuote(
            code=symbol,
            name=stock_name,
            latestPrice=latest_close,
            open=float(latest[1]),
            high=float(latest[2]),
            low=float(latest[3]),
            close=latest_close,
            preClose=float(previous[4]) if previous else 0.0,
            volume=float(latest[5]) if latest[5] is not None else 0.0,
            amount=float(latest[6]) if latest[6] is not None and float(latest[6]) > 0 else 0.0,
            source="local_database",
            updatedAt=str(latest[0])[:10],
            sourceStatus="local_database",
        )

        # 计算涨跌
        if previous and float(previous[4]) > 0:
            prev_close = float(previous[4])
            quote.changePct = round((latest_close / prev_close - 1) * 100, 4)

        return quote

    except Exception as exc:
        logger.warning("database_market_provider: quote query failed for %s: %s", code, exc)
        return None
    finally:
        db.close()


# ── 快速诊断 ────────────────────────────────────────

def get_database_kline_count(code: str) -> int:
    """快速返回某股票的数据库 K 线数量 (不加载全量数据)"""
    symbol = normalize_symbol(code)
    if not symbol:
        return 0
    db = SessionLocal()
    try:
        row = db.execute(
            text("""
                SELECT COUNT(*) FROM daily_prices dp
                JOIN stocks s ON s.id = dp.stock_id
                WHERE s.symbol = :sym
                  AND dp.open > 0 AND dp.close > 0
            """),
            {"sym": symbol},
        ).fetchone()
        return int(row[0]) if row else 0
    except Exception:
        return 0
    finally:
        db.close()
