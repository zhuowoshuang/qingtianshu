# MEMORY-REVIEW-01 最终验证

## 1. 本轮状态

partially_completed

核心复盘、确认、模式和周度闭环已真实运行；AI Provider 当前不可用、Redis 不可用，且三项指定浏览器证据未完整取得，因此不能标记 completed_verified。

## 2. 页面结构

- 复盘首页：/memories?tab=overview
- 记忆时间线：/memories?tab=timeline
- 待复盘：/memories?tab=pending
- 已完成复盘：/memories?tab=completed
- 长期模式：/memories?tab=patterns
- 周度回顾：/memories?tab=weekly

页签状态写入 URL，刷新可恢复。没有把六个页面拼成长页。

## 3. 复盘首页

顶部显示真实计数：已确认记忆 1、待复盘 0、已完成复盘 1、待确认模式 0。包含今日待回看、最近记忆和本周摘要；空状态不填充演示数据。

## 4. 记忆时间线

支持关键词、类型、来源和感受筛选并同步 URL。按日期分组，用户原话、AI 整理、AI 待核实观察和客观事实使用不同层级。详情抽屉已验证；已确认记忆编辑会创建新草稿，不覆盖原文。

## 5. 待复盘和复盘流程

任务 1 来自记忆 6，进入 AI 页面时携带 review_task_id、symbol、用户原话和数据截止。AI Provider 不可用时明确提示；人工结构化复盘仍可确认。确认后任务变为 completed，不能在没有用户结论时完成。

## 6. 已完成复盘

展示当时判断、后续事实、判断变化、感受变化、用户结论和下次提醒。reflection 1 的 data_as_of 固定为 2026-07-15，后续行情更新不会覆盖。

## 7. 长期模式

模式 1 经用户编辑并确认，证据为 reflection 1。之后已停用，use_in_future_context=false；停用后不进入 AI 检索。支持重新启用和软删除。

## 8. 周度回顾

周度记录 1 覆盖 2026-07-12 至 2026-07-18，仅汇总当前用户已确认内容。样本只有 1 条，因此标记 insufficient，仅显示事实计数，不生成交易建议或稳定模式。

## 9. 数据与快照

daily_prices 共 1,312,263 条，日期范围 2025-10-09 至 2026-07-15。交易日历显示 2026-07-17 是当前日前最近开市日，所以页面诚实标记数据滞后并使用 2026-07-15 快照。所有市场事实只取当前日期之前的完整交易日；用户仓位、感受和预期仅来自用户手动表达。

## 10. 隐私与权限

所有记忆、任务、复盘、模式和周度回顾按 user_id 查询。跨用户详情和证据关联被拒绝；软删除或停用内容不会进入未来上下文。用户 3 与用户 19 的记录已在数据库中对账分离。

## 11. 浏览器验收

- 1440：复盘首页、时间线、记忆详情为精确截图；其余桌面状态部分保留为浏览器实际默认宽度。
- 1024：overview 无页面级横向溢出。
- 768：发现筛选栏溢出后修复，复验 768/768。
- 390：overview、pending、memory detail 均无横向溢出。
- Console：读取到的本地业务错误为 0。
- Network：浏览器不提供原生 HAR 导出，未伪造条目。

## 12. 测试

- ReviewTask / Reflection / Pattern / Weekly / Snapshot / User isolation / Migration：7 passed，0 failed。
- 后端全量：418 passed，2 skipped，0 failed；首次运行 124 秒超时已记录，重跑通过。
- 前端全量：9 files，28 passed，0 failed。
- typecheck：通过。
- lint：0 errors，2 个既有 img warning。
- Alembic：隔离副本 upgrade / downgrade / upgrade 通过，真实库在 f6a7b8c9d0e1。
- production build：通过。
- git diff --check：退出 0；只有已有 CRLF 提示。

## 13. 修改文件

后端：

- backend/app/models/ai_memory.py
- backend/app/models/__init__.py
- backend/app/services/memory_review.py
- backend/app/services/ai_companion.py
- backend/app/api/memory_review.py
- backend/app/api/ai_memory.py
- backend/app/main.py
- backend/app/commands/migrate_memory_review_legacy.py
- backend/alembic/versions/f6a7b8c9d0e1_memory_review_workbench.py
- backend/tests/test_memory_review_workbench.py
- backend/tests/test_memory_review_migration.py

前端：

- frontend/src/app/memories/page.tsx
- frontend/src/app/memories/__tests__/page.test.tsx
- frontend/src/app/assistant/page.tsx
- frontend/src/components/Sidebar.tsx
- frontend/src/lib/api.ts

投研驾驶舱主体 frontend/src/app/dashboard/page.tsx 与 HEAD 无差异。

文档与证据：

- docs/product/memory-review-product-spec.md
- docs/product/memory-review-state-machine.md
- docs/product/confirmed-pattern-contract.md
- docs/product/weekly-reflection-contract.md
- docs/api/memory-review-api.md
- design-qa.md
- reports/memory-review-01-* 与 reports/memory-review-01-e2e/*

## 14. 未完成事项

1. AI Provider 当前未配置或不可用，不能完成真实模型回复，只验证了正确上下文和明确降级。
2. Redis 不可用，健康检查为 degraded；本模块同步 CRUD 可用，但生产多实例缓存/任务能力未满足。
3. 没有为另一个空用户制造“无记忆”截图。
4. 唯一模式草稿已经确认，没有为了截图新增假待确认模式。
5. 浏览器控制器后段视口切换两次超时，部分 1440 状态未保留为精确尺寸。
6. 浏览器控制接口不支持原生 HAR 导出。

## 15. 最终判断

本轮仍未完成，不能进入下一阶段。
