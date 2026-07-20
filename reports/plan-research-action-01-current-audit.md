# PLAN-RESEARCH-ACTION-01 当前实现审计

审计日期：2026-07-17  
性质：只读审计；未修改业务代码、模型、迁移或正式数据，未重启服务。

## 1. 审计范围与事实源

- 正式运行库：`backend/stock_agent.db`，以 SQLite `mode=ro` 打开。
- Alembic：`d4e5f6a7b8c9`。
- 模型：`ResearchItem`、`ResearchItemSourceEvent`、`ResearchItemEvent`、`TrackingRecord`、`TrackingEvent`、`TrackingRiskAlert`、`TrackingReviewTask`、`TrackingReviewRecord`。
- API：`/api/research-list*`、`/api/tracking*`、V2结果回填服务。
- 页面：`/research-list`、`/tracking`。
- 证据：WP-01最终验证、状态契约、孤立跟踪迁移、PAGE-02D、PAGE-05C及相关专项测试。

## 2. 正式数据概况

| 对象 | 数量 | 结论 |
|---|---:|---|
| ResearchItem | 8 | 7条活跃；2条系统候选、5条手工添加 |
| TrackingRecord | 7 | active 5、completed 1、archived 1 |
| ResearchItemSourceEvent | 8 | system_candidate 2、user_added 6 |
| ResearchItemEvent | 5 | 事件覆盖明显不足 |
| TrackingEvent | 15 | 与ResearchItemEvent形成两套事件流 |
| TrackingRiskAlert | 1 | 仅review_due；不是通用预警规则 |
| TrackingReviewTask | 1 | horizon=0、pending |
| TrackingReviewRecord | 0 | 尚无正式复盘样本 |
| RealizedOutcome | 130 | legacy pending 55；V2 available 10、not_matured 65 |

一致性结果：活跃ResearchItem重复组0；TrackingRecord孤立记录0；跟踪与研究项用户/股票不一致0；手工研究项错误绑定候选0；手工跟踪误写T+3/T+5/T+10状态0。

研究理由质量：2条为空、2条仅为“1”，共4条明确不合格。此前孤立跟踪迁移证据还保留过“现在在下跌”“这个是风华”等低质量原文；这些历史文本不得被系统自动改写为正式理由。

## 3. 当前对象能力

### ResearchItem

已具备用户、股票、来源、候选快照引用、加入原因、研究状态、计划周期、备注、单用户单股票活跃唯一索引。缺少结构化观察计划、理由质量状态、下一动作、下一检查时间、计划确认版本。

当前`research_status`混合表达研究优先级、风险和复盘阶段，不足以单独描述“计划是否完整”“是否已开始跟踪”“是否有待处理事项”。

### TrackingRecord

已具备类型、入场/退出描述、模拟数量、结果兼容状态、生命周期、软归档与幂等键。但`research_item_id`在模型和数据库仍允许NULL；API会在缺少ResearchItem时自动创建研究项，这与冻结决策“ResearchItem唯一核心对象、TrackingRecord不得无research_item_id”不一致。

### 事件、风险与复盘

- ResearchItemEvent与TrackingEvent并存，无法直接形成统一研究时间线。
- TrackingRiskAlert记录已触发风险，不是可配置的AlertRule。
- ReviewTask/ReviewRecord仅绑定TrackingRecord，未直接绑定ResearchItem。
- 没有ObservationPlan、AlertRule、AlertEvaluation、OutcomeTracking、ResearchActionItem表。

## 4. 当前API缺陷

1. `POST /api/tracking`允许省略`research_item_id`并自动创建ResearchItem。
2. 跟踪创建可以绕过“观察计划已确认”门禁。
3. `POST /api/tracking/outcomes/backfill`由普通用户请求触发全局V2回填，不适合作为正式盘后调度入口。
4. 研究清单PATCH只能写`added_reason/planned_horizon/user_note/research_status`，不能保存或确认结构化计划。
5. 没有预警规则CRUD、盘后检查批次、触发证据和下一检查时间契约。
6. 跟踪详情仅返回事件、风险、任务和复盘，缺少观察计划、预警摘要、行动项及用户级OutcomeTracking。
7. 用户隔离在现有研究/跟踪资源上已实现，但新对象仍需逐表落实`user_id + research_item_id`双重校验。

## 5. 当前页面缺陷

### 研究清单

- 通用展示“隔夜跳空历史样本”和“实际结果进度”，手工研究项得到无价值占位。
- 主操作是查看详情、生成摘要；开始跟踪被折叠在更多菜单，且没有设置观察计划。
- 加入原因只验证非空，无法阻止纯数字、单字符、股票名、行业名及泛化词。
- 来源、研究状态、跟踪状态与结果状态同时出现，没有明确下一步。

### 我的跟踪

- 仍以次日/T+3/T+5/T+10多周期状态表为主体。
- 允许直接输入股票加入跟踪，绕过研究清单和计划确认。
- 没有当前等待确认、失效条件、压力/支撑/量能规则、下一检查时间。
- “同步结果”是用户手工触发全局回填，不符合盘后任务架构。
- 顶部仍有当前不可计算的T+5/T+10统计卡，占用信息层级。
- 选股详情能联动事件/风险/复盘，但还不能联动计划与预警规则。

## 6. 测试现状

已有后端覆盖：跟踪幂等、软归档、完成、用户隔离、风险转复盘、复盘持久化、候选快照、V2结果回填、ResearchItem复用与跨用户引用拒绝。

缺失重点：理由质量、计划状态机、Tracking强制ResearchItem、计划确认门禁、预警规则运算、盘后幂等检查、交易日下一检查时间、手工结果显式启动、统一事件流、行动项、股票切换清空旧详情、研究清单核心动作切换。当前两个正式页面目录没有对应的组件级专项测试。

## 7. WP-01状态

WP-01已经实现交易日历、V2收益协议、缺失值状态、样本协议、孤立跟踪修复及正式/预览隔离；当前库也不存在孤立跟踪，V2结果空值契约无违规。

但`core-loop-02-wp01-final-validation.md`仍标记“等待最终全量回归与进程重启后定级”，且当前正式运行仍是SQLite本地栈。规划结论：WP-01为“实现基本完成、发布基线待复核”，不能直接视为无条件完成。所有依赖交易日、目标日期、V2结果和盘后数据截止的工作包，实施前必须重新执行WP-01发布门禁。

## 8. 当前结论

现有系统已经具备ResearchItem唯一活跃约束、跟踪持久化、事件/风险/复盘雏形和V2结果基础，但尚未形成“研究准备→计划确认→开始跟踪→盘后预警→到期处理→复盘归档”的正式状态机。下一阶段应采用expand–migrate–dual-read/write–contract演进，不推翻现有已验证链路，不用前端条件隐藏代替后端约束。
