"""ORM 模型集中注册。

此处集中导入所有 SQLAlchemy ORM 模型，确保 `Base.metadata` 在测试环境
`Base.metadata.create_all(...)` 时能注册并建出全部表，避免遗漏表导致
测试报 `no such table`。生产环境 `app/main.py` 启动时也会导入本模块。

不修改任何模型字段或业务逻辑，仅集中导入注册。
"""

from app.models.api_config import ApiCallLog, ApiConfig, OperationLog, UserApiConfig, UserApiQuota
from app.models.ai_memory import (
    Conversation,
    ConversationMessage,
    DailyContextSnapshot,
    MemoryEntry,
    MemoryReviewTask,
    MemoryReport,
    ReflectionSession,
    UserConfirmedPattern,
    WeeklyReflection,
)
from app.models.candidate import CandidateBatch, CandidateItem, HorizonScenario, RealizedOutcome
from app.models.daily_price import DailyPrice
from app.models.data_contract import AShareUniverseSnapshot, TradingCalendarSession
from app.models.data_pipeline_run import DataPipelineRun
from app.models.data_resource_version import DataResourceVersion
from app.models.financial_metric import FinancialMetric
from app.models.portfolio import Portfolio, PortfolioPosition
from app.models.refresh_job_run import RefreshJobRun
from app.models.report import BacktestTask, Report, ReportEvent
from app.models.research_report import ResearchReport
from app.models.research_item import ResearchItem
from app.models.setting import Setting
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.stock_status_history import StockStatusHistory
from app.models.technical_indicator import TechnicalIndicator
from app.models.trade_signal import TradeSignal
from app.models.tracking_record import TrackingEvent, TrackingRecord, TrackingReviewRecord, TrackingReviewTask, TrackingRiskAlert
from app.models.user import User
from app.models.watchlist import WatchlistItem, WatchlistSnapshot

__all__ = [
    "ApiCallLog",
    "ApiConfig",
    "Conversation",
    "ConversationMessage",
    "CandidateBatch",
    "CandidateItem",
    "HorizonScenario",
    "RealizedOutcome",
    "BacktestTask",
    "DailyPrice",
    "DailyContextSnapshot",
    "DataPipelineRun",
    "DataResourceVersion",
    "AShareUniverseSnapshot",
    "TradingCalendarSession",
    "FinancialMetric",
    "OperationLog",
    "MemoryEntry",
    "MemoryReport",
    "Portfolio",
    "PortfolioPosition",
    "RefreshJobRun",
    "Report",
    "ReportEvent",
    "ResearchReport",
    "ResearchItem",
    "ReflectionSession",
    "Setting",
    "Stock",
    "StockScore",
    "StockStatusHistory",
    "TechnicalIndicator",
    "TradeSignal",
    "TrackingRecord",
    "TrackingEvent",
    "TrackingRiskAlert",
    "TrackingReviewTask",
    "TrackingReviewRecord",
    "User",
    "UserApiConfig",
    "UserApiQuota",
    "UserConfirmedPattern",
    "WatchlistItem",
    "WatchlistSnapshot",
]
