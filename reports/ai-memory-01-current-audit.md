# AI-MEMORY-01 修改前审计

审计时间：2026-07-18  
审计范围：当前工作区、运行数据库、前后端路由、模型、AI服务、迁移与用户隔离。

## 1. 当前产品主线

- 普通用户一级导航仍为：投研驾驶舱、今日候选、研究清单、策略验证、研究报告、我的跟踪、全市场研究库、设置中心。
- `/dashboard` 仍以市场和板块统计为主，不是“今日陪伴”。
- `/backtest` 仍直接展示策略成熟度和 `0/30` 统计。
- `/research-list`、`/tracking`、`/reports` 仍使用旧产品名称与收益跟踪语义。
- 未发现正式 `/assistant`、`/chat` 或 `/memories` 页面。
- 未发现可携带页面/股票上下文的悬浮AI入口。

## 2. 当前数据模型

已存在并可复用：

- `User`：现有认证和角色体系。
- `Stock`、`DailyPrice`：股票资料和日线数据。
- `ResearchItem`：用户研究对象，具备 `user_id`、股票、来源和候选批次关联。
- `TrackingRecord`：具备 `user_id` 和 `research_item_id`，但仍以跟踪/模拟持仓/收益回填表达为主。
- `Report`：具备用户、股票、候选批次、Markdown/JSON正文和软归档。
- `CandidateBatch`、`CandidateItem`：候选底层数据应保留。

缺失：

- `Conversation`
- `ConversationMessage`
- `MemoryEntry`
- `ReflectionSession`
- `UserConfirmedPattern`
- `DailyContextSnapshot`
- `MemoryReport`
- AI上下文调用审计模型

当前 Alembic revision：`d4e5f6a7b8c9 (head)`。

## 3. 当前正式数据库事实

数据库连接：`sqlite:///./stock_agent.db`（当前本地运行库，不满足多人公网生产要求）。

| 对象 | 记录数 |
|---|---:|
| research_items | 8 |
| tracking_records | 7 |
| reports | 48 |
| candidate_batches | 4 |
| candidate_items | 15 |

旧研究项包含必须原样保留的短文本：`现在在下跌`、`这个是风华`、`1`、`医药`。这些内容不能自动改写为专业理由，只能迁移为 `legacy_import + pending_confirmation`。

7条旧跟踪记录均已关联 `ResearchItem`；其中模拟持仓只能迁移为“旧版模拟跟踪记录”，不得视为真实持仓。

旧报告类型：DAILY 6、DAILY_CANDIDATE 4、STOCK 36、STRATEGY 2。旧报告不得删除，应进入旧版报告归档。

## 4. 当前AI能力

- 只有 `app/services/ai_service.py` 中面向市场/个股/风格报告的 DeepSeek 专用调用。
- Provider写死为数据库中的 `deepseek` 配置，模型默认 `deepseek-chat`。
- 系统提示仍包含“买入/卖出/仓位建议”等旧投资建议语义，与新定位冲突。
- 当前调用不是面向对话的Provider抽象；没有Conversation、消息持久化、SSE、上下文最小化、工具调用审计或草稿确认状态机。
- Provider失败时现有函数返回空文本，不能满足“真实失败状态、不中途伪造回复”的要求。
- 当前配置体系没有冻结指令要求的 `AI_API_BASE_URL`、`AI_API_KEY`、`AI_MODEL`、超时和上下文预算字段。

结论：现有AI服务不能直接作为AI决策陪伴使用，只能保留兼容旧报告调用；需要新增独立、受控的AI Provider和对话编排层。

## 5. 当前API与权限

- 现有研究清单、跟踪、报告API均通过当前用户解析并按 `user_id` 查询，可复用用户隔离方式。
- 未发现 `/api/ai/*`、`/api/memories`、`/api/reflections`、`/api/confirmed-patterns`、`/api/companion/*` 或 `/api/memory-reports`。
- 未发现“只读工具可直接调用、写入工具只产生草稿”的工具权限层。
- 未发现对模型上下文中的记忆ID、数据截止、截断状态和工具结果的审计接口。

## 6. 当前前端

- Next.js App Router，核心页面均直接位于 `frontend/src/app`。
- `Sidebar.tsx` 仍暴露策略验证一级导航。
- `PageShell` 可复用标题、搜索和响应式外壳。
- 研究清单、跟踪和报告页面已具备服务端数据读取、错误状态和部分持久化交互，可作为新页面的迁移基础。
- 没有对话三栏组件、上下文抽屉、记忆草稿确认卡、复盘确认卡或记忆时间线组件。

## 7. 修改边界与实施决定

1. 不删除候选、历史结果、ResearchItem、TrackingRecord和旧Report底层数据。
2. 采用新增表和兼容字段的expand阶段迁移；旧模型继续可读。
3. 旧数据导入必须使用唯一迁移键，重复执行不产生重复MemoryEntry。
4. AI只能通过受控服务读取必要上下文；不得把Session或SQL能力交给模型。
5. AI生成的记忆、复盘和长期模式一律先保存为草稿；只有显式确认接口可转正式状态。
6. Provider未配置时返回明确不可用状态；正式页面不得用预览回复替代。
7. 生产数据库当前为SQLite，AI-MEMORY功能可以在隔离/本地环境实施和验证，但多人公网发布仍受PostgreSQL、Redis、worker和scheduler阻塞。

## 8. 修改前结论

当前项目尚不具备AI决策陪伴和记忆闭环。本轮必须完成真实数据模型、确认写入、用户隔离、Provider错误边界和核心页面后，才能改变导航。仅改名称或增加静态聊天框不构成完成。
