# qszs-akshare-lab → 清数智算 标准迁移包

> 版本: 1.0.0 | 日期: 2026-07-07
> 这不是实际迁移 — 这是未来主项目接入时的参考合同和验收标准。

## 这个迁移包是什么

一份标准化的迁移合同文档集，定义：
- 哪些模块可以从 qszs-akshare-lab 迁入清数智算主项目
- 每个模块的数据合同、API 合同、DB Schema 合同
- 前端内容规则 (什么能展示、什么不能展示)
- 分阶段接入计划
- 迁移前后验收 SQL
- 回滚方案

## 适用阶段

- **清数智算主项目已存在**，需要接入真实 A股/港股数据
- 主项目前端/后端有基础框架
- 接受"核心池 21 只优先，全市场后续扩展"的策略

## 不适用阶段

- 清数智算主项目尚未创建
- 需要全市场 8000+ 只股票全覆盖
- 需要 AI 投研报告
- 需要财务分析/新闻/公告/研报
- 需要交易信号/回测/量化策略

## 当前可迁移能力

| 能力 | 覆盖 | 置信度 | 迁移等级 |
|---|---|---|---|
| A股核心池快照 (13只) | 100% | HIGH | SAFE_TO_MIGRATE |
| A股核心池K线 (13只) | 100% | HIGH | SAFE_TO_MIGRATE |
| A股核心池估值 (PE/PB/市值) | 100% | HIGH | SAFE_TO_MIGRATE |
| 港股核心池快照 (8只) | 100% | HIGH | SAFE_TO_MIGRATE |
| 港股核心池K线 (8只) | 100% | HIGH | SAFE_TO_MIGRATE |
| 港股核心池估值 (PE/市值) | 100% | HIGH | SAFE_TO_MIGRATE |
| Provider 稳定性统计 | 100% | HIGH | SAFE_TO_MIGRATE |
| Readiness 分级 (L1/L2) | 100% | HIGH | SAFE_TO_MIGRATE |
| 非AI数据摘要报告 | 100% | MEDIUM | MIGRATE_WITH_ADAPTER |

## 当前不可迁移能力

- L3_REPORTABLE (0/21)
- 港股 PB (0/8, NOT_SUPPORTED_BY_PROVIDER)
- 全市场真实覆盖 (8292/8313 = NOT_CHECKED)
- 财务指标 (ROE/EPS/毛利率/现金流)
- 新闻/公告/研报
- AI 研究观察报告
- 交易信号/回测/策略
- 买入/卖出/目标价/仓位建议

## 使用方式

1. 将 `migration_package/` 复制到清数智算主项目 `docs/migration/` 下
2. 按 MIGRATION_CHECKLIST.md 逐项执行验收
3. 按 BACKEND_INTEGRATION_PLAN.md 分三阶段接入
4. 每阶段完成后运行 ACCEPTANCE_SQL.md 中的验证 SQL
5. 如失败，按 ROLLBACK_PLAN.md 回滚
