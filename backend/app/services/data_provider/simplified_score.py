"""
简化评分算法 — 基于 Tushare 结构化数据的展示级评分
不是专业投研模型，页面必须标注"简化评分"
不构成投资建议
"""
from __future__ import annotations
from typing import Optional


def calculate_score(pe: Optional[float], pb: Optional[float], roe: Optional[float],
                    eps: Optional[float], change_pct: Optional[float]) -> int:
    """简化评分：基础 50 分，根据估值/盈利/动量调整"""
    score = 50

    # 估值
    if pe is not None and pe > 0:
        if pe < 15:
            score += 12
        elif pe < 30:
            score += 8
        elif pe > 50:
            score -= 8

    if pb is not None:
        if pb < 1:
            score += 8
        elif pb < 3:
            score += 5
        elif pb > 6:
            score -= 6

    # 盈利
    if roe is not None:
        if roe > 10:
            score += 15
        elif roe > 5:
            score += 8
        elif roe < 3:
            score -= 5

    if eps is not None and eps > 0:
        score += 5

    # 价格动量
    if change_pct is not None:
        if change_pct > 3:
            score += 4
        elif change_pct > 0:
            score += 2
        elif change_pct < -3:
            score -= 4

    return max(0, min(100, score))


def get_rating(score: int) -> str:
    if score >= 75:
        return "推荐"
    elif score >= 60:
        return "观察"
    return "谨慎"


def generate_entry_logic(sector: str, roe: Optional[float], pe: Optional[float],
                         pb: Optional[float], change_pct: Optional[float]) -> str:
    """生成入池逻辑短标签，最多 3 个，用｜分隔"""
    tags = []

    # 行业标签
    if sector in ("白酒", "食品饮料", "医药"):
        tags.append("消费龙头")
    elif sector in ("银行",):
        tags.append("银行资产")
    elif sector in ("证券",):
        tags.append("券商弹性")
    elif sector in ("电子", "元器件", "通信", "计算机", "半导体"):
        tags.append("科技方向")
    elif sector in ("家电", "汽车"):
        tags.append("制造龙头")
    elif sector in ("有色金属", "煤炭", "钢铁"):
        tags.append("周期资源")
    elif sector:
        tags.append(sector[:4])

    # 盈利标签
    if roe is not None and roe > 10:
        tags.append("盈利强")
    elif roe is not None and roe > 5:
        tags.append("盈利稳")

    # 估值标签
    if pb is not None and pb < 1:
        tags.append("低PB")
    elif pe is not None and pe > 0 and pe < 20:
        tags.append("估值合理")

    # 动量标签
    if change_pct is not None and change_pct > 3:
        tags.append("情绪回暖")
    elif change_pct is not None and change_pct < -3:
        tags.append("短线调整")

    return "｜".join(tags[:3]) if tags else "待分析"


def generate_risk_tags(pe: Optional[float], pb: Optional[float], roe: Optional[float],
                       change_pct: Optional[float], concept_source: str = "") -> list[str]:
    """生成风险标签，最多 2 个"""
    tags = []
    if pe is not None and pe > 40:
        tags.append("估值偏高")
    if pb is not None and pb > 5:
        tags.append("PB偏高")
    if roe is not None and roe < 5:
        tags.append("盈利偏弱")
    if change_pct is not None and change_pct < -3:
        tags.append("短线走弱")
    if concept_source == "local_mapping":
        tags.append("概念待核验")
    return tags[:2]
