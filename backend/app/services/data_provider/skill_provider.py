"""
Skill 解释层：只用于生成解释型内容，不允许生成行情价格。
调用失败时返回 None，不阻塞页面数据。
"""
from __future__ import annotations
import logging
from typing import Optional
from .types import SkillExplanation

logger = logging.getLogger(__name__)


def generate_stock_reason(code: str, name: str, data: dict) -> Optional[SkillExplanation]:
    """生成股票研究解释（不用于行情）"""
    price = data.get("latestPrice", 0)
    change = data.get("changePct", 0)
    sector = data.get("sector", "")
    if not price:
        return None
    direction = "上涨" if change > 0 else "下跌" if change < 0 else "持平"
    content = f"{name}({code}) 当前价格 {price:.2f}，{direction} {abs(change):.2f}%。"
    if sector:
        content += f" 所属板块：{sector}。"
    content += " 以上为公开数据分析，仅供研究参考。"
    return SkillExplanation(type="reason", content=content, source="skill")


def generate_daily_market_summary(sector_data: list[dict]) -> Optional[SkillExplanation]:
    """生成每日市场摘要"""
    if not sector_data:
        return None
    top3 = sorted(sector_data, key=lambda x: x.get("changePct", 0), reverse=True)[:3]
    content = "今日板块表现："
    for s in top3:
        content += f"{s.get('sectorName', '')} {s.get('changePct', 0):+.2f}%；"
    content += " 以上为公开数据分析，仅供研究参考。"
    return SkillExplanation(type="summary", content=content, source="skill")


def explain_risk_tags(tags: list[str]) -> Optional[SkillExplanation]:
    """解释风险标签含义"""
    if not tags:
        return None
    content = "风险标签说明："
    for t in tags:
        content += f"{t}；"
    return SkillExplanation(type="risk_explanation", content=content, source="skill")
