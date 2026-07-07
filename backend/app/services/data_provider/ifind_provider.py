"""
iFinD 数据源适配器（预留，未接入）
当前状态：reserved / not_configured
不允许返回假数据。

注意：主环境变量为 IFIND_AUTH_TOKEN（与 config.py / ifind_skill_client.py 一致）。
IFIND_API_KEY 仅作为旧配置 fallback，不应作为主判断条件。
"""
from __future__ import annotations
import os
from typing import Optional
from .types import StockQuote, KlineBar, SourceStatus


def is_available() -> bool:
    # 主变量 IFIND_AUTH_TOKEN；旧变量 IFIND_API_KEY 仅作 fallback
    return bool(os.getenv("IFIND_AUTH_TOKEN") or os.getenv("IFIND_API_KEY"))


def get_status() -> SourceStatus:
    if is_available():
        return SourceStatus(
            source="ifind",
            provider="ifind",
            message="iFinD 已配置但尚未实现数据获取逻辑",
            scope="unavailable",
        )
    return SourceStatus(
        source="ifind_reserved",
        provider="ifind",
        message="iFinD 未配置（需要 IFIND_AUTH_TOKEN 环境变量）",
        scope="unavailable",
    )


def get_quote(code: str) -> Optional[StockQuote]:
    # 当前不返回假数据
    return None


def get_kline(code: str, days: int = 120) -> list[KlineBar]:
    return []
