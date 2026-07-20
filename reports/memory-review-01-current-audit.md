# MEMORY-REVIEW-01 当前实现审计

审计时间：2026-07-18（Asia/Shanghai）  
审计方式：只读检查 ORM、Alembic、FastAPI 路由、Next.js 页面、前端 API 客户端、专项测试和当前 SQLite 数据库。

## 范围与冻结边界

- 本轮正式路由为 `/memories`，只重构“复盘与记忆”及其直接依赖。
- `/dashboard` 当前被上一轮替换成“今日陪伴”，与用户明确要求保留的原投研驾驶舱冲突。仓库 `HEAD` 中仍保留完整的“A股四大板块总览”实现，可按原文件恢复，不重构驾驶舱业务布局。
- 行情只读取数据库 `daily_prices`，正式显示最近一个完整交易日；当前数据库最新交易日为 `2026-07-15`。本轮不得使用自然日、盘中数据或实时行情措辞。
- 目标视觉图：`C:\Users\dazhu\AppData\Local\Temp\codex-clipboard-8d764fa6-9408-48f9-b00a-d3e806a15478.png`。该图是信息密度和视觉层级参考，不照抄其演示数字，也不把六个完整页面拼成一屏。

## 当前数据库事实

- 运行数据库：`F:\tools\融资衔 - 副本\backend\stock_agent.db`（配置值 `sqlite:///./stock_agent.db`，以后端工作目录解析）。
- Alembic revision：`e5f6a7b8c9d0`。
- `daily_prices`：1,312,263 条，日期范围 `2025-10-09` 至 `2026-07-15`。
- `memory_entries`：8 条；用户 3 有 3 条，用户 19 有 5 条。
- `reflection_sessions`：0 条。
- `user_confirmed_patterns`：0 条。
- `conversations`：0 条。
- `memory_reports`：1 条。
- 当前没有 `memory_review_tasks` 和 `weekly_reflections` 表。

## 现有模型与能力

| 对象 | 当前能力 | 关键缺口 |
|---|---|---|
| MemoryEntry | quick/deep、草稿/确认、原文、AI整理/观察、软删除、用户隔离 | 列表只支持 level/symbol/status；无全文、日期、来源、确认状态分页；无明确情绪/自述状态/下次回看字段 |
| ReflectionSession | 草稿、确认、软删除、计划回看日期 | 无任务关联、事实快照、判断变化、感受变化、用户结论、下次提醒；完成与任务状态未形成事务闭环 |
| UserConfirmedPattern | 文本、AI整理、记忆证据、软删除 | 无独立草稿创建/确认流程、复盘证据、启停状态和“允许未来引用”开关 |
| Conversation | 股票上下文与消息持久化 | 无 review_task_id，`/assistant?mode=review` 无法证明读取了指定复盘任务 |
| DailyContextSnapshot | 用户日快照基础表 | 当前复盘页面未使用；行情上下文未显式排除当日未完成数据 |
| MemoryReport | 已确认记忆的确定性汇编 | 不是本轮周度回顾状态机，缺少草稿/用户确认双快照 |

## 当前接口

- 已有：`GET/POST/PATCH/DELETE /api/memories` 相关端点、`/api/reflections`、`/api/confirmed-patterns`、对话与记忆报告端点。
- 缺失：`GET /api/memory-review/overview`、复盘任务 CRUD/状态端点、周度回顾端点、长期模式启用/停用/确认草稿端点。
- `GET /api/memories` 固定最多 200 条，无分页元数据，不满足正式列表契约。
- 当前 `confirmed-patterns/confirm-draft` 是“用户确认动作”但名称和职责混杂；本轮保留兼容入口，同时新增清晰的草稿与确认端点。
- 对话消息审计记录的 `data_as_of` 当前写入请求时间，而不是实际行情截止时间；需要改为受控上下文中的交易日。

## 当前前端

- `/memories` 只有 `timeline / pending / reflections / patterns` 四个本地状态页签。
- 页签点击不写 URL；刷新不能恢复完整筛选；没有 overview/completed/weekly。
- 时间线未按日期分组，未提供搜索、筛选、详情抽屉和编辑确认流程。
- 没有 ReviewTask 与 `/assistant?mode=review&review_task_id=` 的真实上下文链路。
- 周度回顾、模式启停和模式证据查看均不存在。
- 当前空状态较大，且不同业务状态没有独立下一动作。

## 数据与金融边界缺陷

1. `build_stock_context` 直接取股票最新日线，没有加 `trade_date < 当日` 的完整交易日保护。
2. `/companion/today` 直接取全库最大交易日，同样没有排除当日未完成记录。
3. 复盘事实没有固定快照，后续数据可能改变阅读时看到的“后来事实”。
4. 市场数据只能证明日线价量，不得推断基本面改善、真实持仓、盈亏或心理状态。

## 本轮最小安全改动

1. 新增 `MemoryReviewTask` 与 `WeeklyReflection`，并为复盘、长期模式和对话补充任务/快照/证据/启停字段；使用 Alembic expand 迁移。
2. 实现 overview、时间线筛选分页、任务状态机、复盘确认闭环、模式草稿/确认/启停、周度事实草稿/确认 API；所有资源按 user_id 隔离。
3. 重构 `/memories` 为六个 URL 页签，使用真实 API、模块级错误和紧凑空状态；与 `/assistant` 传递 review_task_id。
4. 将行情截止统一限制为数据库中 `date.today()` 之前的最新交易日；复盘和周度确认后固定快照。
5. 恢复仓库基线中的原投研驾驶舱页面，只恢复 `frontend/src/app/dashboard/page.tsx`，不修改驾驶舱组件和业务接口。

## 明确不实现

- 实时行情、盘中预警、券商持仓、真实成本与盈亏。
- 胜率、夏普、回撤、策略收益、心理评分。
- 未配置 AI Provider 时的伪 AI 总结。Provider 不可用必须显示不可用；用户仍可用确定性事实和手工复盘完成流程。
- 将旧策略验证、报告或跟踪记录自动解释成心理记忆。

## 迁移与回滚原则

- 不删除原表和原文；新表、新列均为 expand 变更。
- 旧 `memory_entries` 保持原状态，不自动确认、不自动生成模式。
- 可从新增 revision 降级回 `e5f6a7b8c9d0`；降级只删除本轮新增表/列，不触碰既有记忆原文。
