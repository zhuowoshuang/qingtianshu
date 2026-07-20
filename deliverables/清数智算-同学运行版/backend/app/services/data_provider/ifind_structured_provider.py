"""
iFinD 结构化数据适配器
将 iFinD MCP 的 markdown 返回解析为结构化数据
用于填补 Tushare 的数据缺口（PE/PB/ROE/EPS 等）
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Optional

logger = logging.getLogger(__name__)

_token: Optional[str] = None
_base_url: Optional[str] = None
_initialized = False
_last_request_at: float = 0.0
_MIN_INTERVAL = 1.0  # iFinD 请求间隔


def _ensure_config():
    global _token, _base_url, _initialized
    if _initialized:
        return
    _initialized = True
    _token = os.getenv("IFIND_AUTH_TOKEN", "").strip()
    _base_url = os.getenv("IFIND_MCP_BASE_URL", "https://api-mcp.51ifind.com:8643/ds-mcp-servers").strip()


def is_available() -> bool:
    _ensure_config()
    return bool(_token)


def _throttle():
    global _last_request_at
    now = time.time()
    elapsed = now - _last_request_at
    if elapsed < _MIN_INTERVAL:
        time.sleep(_MIN_INTERVAL - elapsed)
    _last_request_at = time.time()


def _call_tool(tool_name: str, arguments: dict, timeout: int = 30) -> Optional[dict]:
    """调用 iFinD MCP 工具，返回解析后的数据"""
    _ensure_config()
    if not _token:
        return None
    try:
        import requests
        stock_url = f"{_base_url}/hexin-ifind-ds-stock-mcp"
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Authorization": _token,
        }
        # Initialize
        _throttle()
        init = {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                       "clientInfo": {"name": "qingshu-structured", "version": "1.0.0"}},
        }
        resp = requests.post(stock_url, json=init, headers=headers, verify=False, timeout=15)
        sid = resp.headers.get("Mcp-Session-Id", "")
        if sid:
            headers["Mcp-Session-Id"] = sid
        requests.post(stock_url, json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                      headers=headers, verify=False, timeout=5)

        # Call tool
        _throttle()
        payload = {
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
        resp = requests.post(stock_url, json=payload, headers=headers, verify=False, timeout=timeout)
        data = resp.json()
        result = data.get("result", {})
        for item in result.get("content", []):
            if isinstance(item, dict) and item.get("type") == "text":
                raw = item.get("text", "")
                try:
                    inner = json.loads(raw)
                    # iFinD 返回格式: {code: 1, data: {answer: "..."}}
                    if inner.get("code") == 1 and "data" in inner:
                        answer = inner["data"].get("answer", "")
                        return {"answer": answer, "code": 1}
                    return inner
                except:
                    return {"answer": raw, "code": 1}
        return None
    except Exception as e:
        logger.warning(f"iFinD call {tool_name} failed: {e}")
        return None


def _parse_markdown_table(text: str) -> list[dict]:
    """解析 markdown 表格为 dict 列表"""
    if not text:
        return []
    lines = text.strip().split("\n")
    if len(lines) < 3:
        return []

    # 找到表头
    header_line = None
    data_start = 0
    for i, line in enumerate(lines):
        if "|" in line and "---" not in line:
            header_line = line
            data_start = i + 2  # 跳过分隔行
            break

    if not header_line:
        return []

    headers = [h.strip() for h in header_line.split("|") if h.strip()]
    rows = []
    for line in lines[data_start:]:
        if "|" not in line:
            break
        cells = [c.strip() for c in line.split("|") if c.strip()]
        if len(cells) >= len(headers):
            row = {}
            for j, h in enumerate(headers):
                row[h] = cells[j] if j < len(cells) else ""
            rows.append(row)
    return rows


def _safe_float(val) -> Optional[float]:
    if val is None or val == "" or val == "-" or val == "--":
        return None
    try:
        v = float(str(val).replace(",", "").replace("%", "").replace("亿", "").replace("万", ""))
        return None if v != v else v
    except (ValueError, TypeError):
        return None


def get_stock_basic(code: str) -> Optional[dict]:
    """获取股票基本信息"""
    result = _call_tool("get_stock_info", {"query": code})
    if not result:
        return None

    answer = result.get("answer", result.get("raw", ""))
    rows = _parse_markdown_table(answer)
    if not rows:
        return None

    r = rows[0]
    return {
        "code": code,
        "name": r.get("证券简称", r.get("name", "")),
        "industry": r.get("所属行业", r.get("行业", "")),
        "area": r.get("省份", r.get("地区", "")),
        "market": r.get("市场", ""),
        "list_date": r.get("首发上市日期", r.get("上市日期", "")),
        "source": "ifind",
        "sourceStatus": "ifind_live",
    }


def _find_column(row: dict, *keywords: str) -> Optional[float]:
    """在行数据中查找匹配关键词的列"""
    for key, val in row.items():
        for kw in keywords:
            if kw in key:
                return _safe_float(val)
    return None


def _find_column_str(row: dict, *keywords: str) -> str:
    """在行数据中查找匹配关键词的列（字符串）"""
    for key, val in row.items():
        for kw in keywords:
            if kw in key:
                return str(val).strip()
    return ""


def get_quote(code: str) -> Optional[dict]:
    """获取最新行情（含 PE/PB）"""
    profile = get_stock_basic(code)
    name = profile.get("name", "") if profile else ""

    result = _call_tool("get_stock_performance", {"query": f"{name} {code} 最新收盘价 涨跌幅 市盈率 市净率"})
    if not result:
        return None

    answer = result.get("answer", result.get("raw", ""))
    rows = _parse_markdown_table(answer)
    if not rows:
        return None

    # 按日期降序，取最新一条
    r = rows[0]
    latest_price = _find_column(r, "收盘价", "最新价")
    change_pct = _find_column(r, "涨跌幅")
    pe = _find_column(r, "市盈率", "PE")
    pb = _find_column(r, "市净率", "PB")
    trade_date = _find_column_str(r, "交易日期", "日期", "最新交易日期")

    return {
        "code": code,
        "name": name,
        "latestPrice": latest_price,
        "changePct": change_pct,
        "pe": pe,
        "pb": pb,
        "source": "ifind",
        "updatedAt": trade_date,
        "sourceStatus": "ifind_live",
    }


def get_financial_data(code: str) -> Optional[dict]:
    """获取财务数据（ROE/EPS/毛利率/净利率）"""
    profile = get_stock_basic(code)
    name = profile.get("name", "") if profile else ""

    result = _call_tool("get_stock_financials", {"query": f"{name} {code} ROE EPS 毛利率 净利率"})
    if not result:
        return None

    answer = result.get("answer", result.get("raw", ""))
    rows = _parse_markdown_table(answer)
    if not rows:
        return None

    # 取最新一期
    r = rows[0]
    roe = _find_column(r, "ROE", "净资产收益率")
    eps = _find_column(r, "EPS", "基本每股收益", "每股收益")
    gross_margin = _find_column(r, "毛利率", "销售毛利率")
    net_margin = _find_column(r, "净利率", "销售净利率")
    period = _find_column_str(r, "期", "报告期", "日期")

    return {
        "code": code,
        "report_period": period,
        "roe": roe,
        "eps": eps,
        "grossprofit_margin": gross_margin,
        "netprofit_margin": net_margin,
        "source": "ifind",
        "sourceStatus": "ifind_live",
    }


def get_industry(code: str) -> str:
    """获取行业"""
    profile = get_stock_basic(code)
    return profile.get("industry", "") if profile else ""
