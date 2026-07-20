"""统一数据源类型定义 — 清数智算结构化数据层"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime


# ── 数据状态枚举 ──────────────────────────────────────

SOURCES = {
    "tushare_live": "Tushare 数据",
    "tushare_cache": "Tushare 缓存",
    "public_live": "公开数据源(BaoStock)",
    "stale_cache": "缓存数据",
    "cache": "本地缓存",
    "unavailable": "数据暂不可用",
    "ifind_explanation": "iFinD AI 解读",
    "skill_explanation": "AI 解释",
    "local_mapping": "本地映射",
}

SCOPES = [
    "full_market", "candidate_pool", "watchlist", "single_stock",
    "sector", "concept", "demo_sample", "unavailable",
]


# ── 数据类型 ──────────────────────────────────────────

@dataclass
class StockProfile:
    """股票基本面 profile（来自 Tushare stock_basic）"""
    code: str = ""
    name: str = ""
    market: str = ""
    exchange: str = ""
    industry: str = ""
    area: str = ""
    list_date: str = ""
    source: str = ""
    sourceStatus: str = ""

@dataclass
class StockQuote:
    code: str = ""
    name: str = ""
    latestPrice: float = 0.0
    changePct: float = 0.0
    open: float = 0.0
    high: float = 0.0
    low: float = 0.0
    close: float = 0.0
    preClose: float = 0.0
    volume: float = 0.0
    amount: float = 0.0
    pe: Optional[float] = None
    pb: Optional[float] = None
    marketCap: Optional[float] = None
    sector: str = ""
    concepts: list[str] = field(default_factory=list)
    source: str = ""
    updatedAt: str = ""
    sourceStatus: str = ""


@dataclass
class KlineBar:
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float = 0
    changePct: float = 0
    source: str = ""


@dataclass
class SectorRankItem:
    rank: int
    sectorName: str
    changePct: float
    code: str = ""
    name: str = ""
    type: str = "industry"          # industry / concept / theme
    volume: float = 0
    amount: float = 0
    sentimentScore: Optional[float] = None
    sentimentLabel: str = "未知"     # 强势 / 回暖 / 分化 / 承压 / 未知
    mainline: bool = False
    reason: str = ""
    leadingStock: str = ""
    source: str = ""
    sourceStatus: str = ""
    missingFields: list[str] = field(default_factory=list)


@dataclass
class WatchStockItem:
    code: str
    name: str
    latestPrice: float
    changePct: float
    sector: str = ""
    concepts: list[str] = field(default_factory=list)
    source: str = ""
    updatedAt: str = ""
    sourceStatus: str = ""


@dataclass
class WeeklyTopGainerItem:
    rank: int
    code: str
    name: str
    changePct: float
    sector: str = ""
    concepts: list[str] = field(default_factory=list)
    source: str = ""
    scope: str = "candidate_pool"


@dataclass
class SourceStatus:
    source: str = "unavailable"
    provider: str = "none"
    isRealtime: bool = False
    isCached: bool = False
    isStale: bool = False
    updatedAt: str = ""
    message: str = ""
    missingFields: list[str] = field(default_factory=list)
    scope: str = "unavailable"


@dataclass
class ValuationData:
    """估值数据（来自 Tushare daily_basic）"""
    code: str = ""
    pe: Optional[float] = None
    pe_ttm: Optional[float] = None
    pb: Optional[float] = None
    ps: Optional[float] = None
    ps_ttm: Optional[float] = None
    total_mv: Optional[float] = None
    circ_mv: Optional[float] = None
    turnover_rate: Optional[float] = None
    turnover_rate_f: Optional[float] = None
    volume_ratio: Optional[float] = None
    dv_ratio: Optional[float] = None
    dv_ttm: Optional[float] = None
    source: str = ""
    sourceStatus: str = ""


@dataclass
class FinancialIndicator:
    """财务指标（来自 Tushare fina_indicator）"""
    code: str = ""
    report_period: str = ""
    roe: Optional[float] = None
    roe_yoy: Optional[float] = None
    grossprofit_margin: Optional[float] = None
    netprofit_margin: Optional[float] = None
    debt_to_assets: Optional[float] = None
    netprofit_yoy: Optional[float] = None
    or_yoy: Optional[float] = None
    eps: Optional[float] = None
    bps: Optional[float] = None
    source: str = ""
    sourceStatus: str = ""


@dataclass
class DataSourceStatus:
    """数据源状态 — 详细版"""
    tushare_configured: bool = False
    tushare_available: bool = False
    tushare_proxy_configured: bool = False
    tushare_last_test: str = ""
    tushare_last_error: str = ""
    ifind_configured: bool = False
    ifind_available: bool = False
    ifind_tools_list_available: bool = False
    ifind_tools_call_available: bool = False
    ifind_generation_available: bool = False
    ifind_mode: str = "skill_explanation_only"
    ifind_last_test: str = ""
    ifind_last_error: str = ""
    baostock_available: bool = False
    akshare_available: bool = False
    akshare_note: str = "临时公开源，部分接口间接依赖东方财富"
    cache_enabled: bool = True
    cache_path: str = ""
    cache_item_count: int = 0
    mode: str = "unavailable"
    disclaimer: str = "数据来源：Tushare/iFinD/公开数据源，仅供研究辅助，不构成投资建议。"


# ── Skill 解释层（仅解释，不生成行情） ──────────────────

@dataclass
class SkillExplanation:
    type: str = ""      # reason / summary / risk_explanation
    content: str = ""
    source: str = "skill"
    generatedAt: str = ""
    cached: bool = False
