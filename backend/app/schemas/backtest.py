from __future__ import annotations

from pydantic import BaseModel, Field


class BacktestRequest(BaseModel):
    strategy: str = Field(default="qingshu_1_short", min_length=1, max_length=80)
    strategy_id: str | None = Field(default=None, min_length=1, max_length=80)
    stock_symbol: str | None = Field(default=None, min_length=1, max_length=20)
    stock_code: str | None = Field(default=None, min_length=1, max_length=20)
    stock_name: str | None = Field(default=None, max_length=100)
    market: str = Field(default="A_SHARE", pattern="^(A_SHARE|HK)$")
    start_date: str = Field(default="2020-01-01", pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: str = Field(default="2025-12-31", pattern=r"^\d{4}-\d{2}-\d{2}$")
    rebalance: str = Field(default="monthly", pattern="^(monthly|quarterly)$")
    rebalance_frequency: str | None = Field(default=None, pattern="^(monthly|quarterly)$")
    initial_capital: float = Field(default=1000000.0, gt=0, le=10_000_000_000)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)

    @property
    def resolved_strategy_id(self) -> str:
        return self.strategy_id or self.strategy

    @property
    def resolved_stock_code(self) -> str | None:
        return self.stock_code or self.stock_symbol

    @property
    def resolved_rebalance_frequency(self) -> str:
        return self.rebalance_frequency or self.rebalance


class BacktestResult(BaseModel):
    total_return: float
    annual_return: float
    benchmark_return: float
    excess_return: float
    max_drawdown: float
    sharpe_ratio: float
    win_rate: float
    total_trades: int
    equity_curve: list[dict]
    monthly_returns: list[dict]
    trade_log: list[dict]


class HoldingItem(BaseModel):
    symbol: str
    buy_date: str
    shares: int


class SimulateRequest(BaseModel):
    holdings: list[HoldingItem]


class SimulateResult(BaseModel):
    total_invested: float
    current_value: float
    total_return: float
    total_pnl: float
    benchmark_return: float
    excess_return: float
    holdings: list[dict]
    equity_curve: list[dict]
    monthly_returns: list[dict]
