"""
股票目录服务 — 快速查询全市场股票信息
从 data_catalog JSON 文件加载，支持按行业、概念、标签筛选
"""
from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

CATALOG_DIR = Path(__file__).resolve().parents[2] / "data_catalog"
_catalog: Optional[dict] = None
_industry_groups: Optional[dict] = None


def _load_catalog():
    global _catalog
    if _catalog is not None:
        return

    today = date.today().isoformat()
    catalog_file = CATALOG_DIR / f"stock_catalog_{today}.json"
    if not catalog_file.exists():
        # 尝试找最近的
        files = sorted(CATALOG_DIR.glob("stock_catalog_*.json"), reverse=True)
        if files:
            catalog_file = files[0]
        else:
            _catalog = {"metadata": {"total_stocks": 0, "stats": {}}, "stocks": []}
            return

    try:
        _catalog = json.loads(catalog_file.read_text(encoding="utf-8"))
        logger.info(f"Loaded catalog: {catalog_file.name} ({_catalog['metadata']['total_stocks']} stocks)")
    except Exception as e:
        logger.error(f"Failed to load catalog: {e}")
        _catalog = {"metadata": {"total_stocks": 0, "stats": {}}, "stocks": []}


def _load_industry_groups():
    global _industry_groups
    if _industry_groups is not None:
        return

    today = date.today().isoformat()
    groups_file = CATALOG_DIR / f"industry_groups_{today}.json"
    if not groups_file.exists():
        files = sorted(CATALOG_DIR.glob("industry_groups_*.json"), reverse=True)
        if files:
            groups_file = files[0]
        else:
            _industry_groups = {}
            return

    try:
        _industry_groups = json.loads(groups_file.read_text(encoding="utf-8"))
    except Exception as e:
        logger.error(f"Failed to load industry groups: {e}")
        _industry_groups = {}


def get_catalog_stats() -> dict:
    """获取目录统计信息"""
    _load_catalog()
    return _catalog.get("metadata", {}).get("stats", {})


def search_stocks(
    keyword: str = "",
    market: str = "",
    industry: str = "",
    concept: str = "",
    tag: str = "",
    has_pe: bool = False,
    has_financial: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """搜索股票目录"""
    _load_catalog()
    stocks = _catalog.get("stocks", [])

    # 过滤
    results = stocks

    if keyword:
        kw = keyword.lower()
        results = [s for s in results if kw in s.get("symbol", "").lower() or kw in s.get("name", "").lower()]

    if market:
        results = [s for s in results if s.get("market") == market]

    if industry:
        results = [s for s in results if industry in s.get("industry", "")]

    if concept:
        results = [s for s in results if concept in s.get("concepts", [])]

    if tag:
        results = [s for s in results if tag in s.get("tags", [])]

    if has_pe:
        results = [s for s in results if s.get("pe") is not None]

    if has_financial:
        results = [s for s in results if s.get("roe") is not None]

    total = len(results)
    results = results[offset:offset + limit]

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "stocks": results,
    }


def get_stock_by_symbol(symbol: str) -> Optional[dict]:
    """按代码查询单只股票"""
    _load_catalog()
    for s in _catalog.get("stocks", []):
        if s.get("symbol") == symbol:
            return s
    return None


def get_industry_list() -> list[dict]:
    """获取行业列表及股票数量"""
    _load_industry_groups()
    result = []
    for industry, symbols in sorted(_industry_groups.items(), key=lambda x: -len(x[1])):
        result.append({
            "industry": industry,
            "count": len(symbols),
            "sample_symbols": symbols[:5],
        })
    return result


def get_stocks_by_industry(industry: str, limit: int = 50) -> list[dict]:
    """按行业查询股票"""
    _load_catalog()
    stocks = _catalog.get("stocks", [])
    return [s for s in stocks if industry in s.get("industry", "")][:limit]


def get_concept_list() -> list[dict]:
    """获取概念列表"""
    _load_catalog()
    concept_map = {}
    for s in _catalog.get("stocks", []):
        for c in s.get("concepts", []):
            if c not in concept_map:
                concept_map[c] = []
            concept_map[c].append(s["symbol"])
    return [{"concept": k, "count": len(v), "symbols": v[:5]} for k, v in sorted(concept_map.items(), key=lambda x: -len(x[1]))]
