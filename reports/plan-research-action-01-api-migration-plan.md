# PLAN-RESEARCH-ACTION-01 API、迁移与实施规划

## 1. API契约规划

保持现有路径兼容，新增V2字段和子资源；破坏性约束分阶段启用。

### ResearchItem与计划

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/research-list` | 返回summary、items、current_stage、next_action；候选参考按来源条件返回 |
| GET | `/api/research-list/{id}` | 研究对象聚合详情，含计划、跟踪摘要、行动项、事件 |
| POST | `/api/research-list` | 创建/复用ResearchItem；系统理由只写草稿 |
| POST | `/api/research-list/{id}/plans` | 新建计划草稿，支持`Idempotency-Key` |
| PATCH | `/api/research-list/{id}/plans/{plan_id}` | 修改草稿；已确认版本不可静默覆盖 |
| POST | `/api/research-list/{id}/plans/{plan_id}/confirm` | 校验理由质量和必填字段后确认 |
| POST | `/api/research-list/{id}/start-tracking` | 从已确认计划事务性创建Tracking/Alert/Outcome选择 |
| POST | `/api/research-list/{id}/complete` | 仅在复盘满足后完成 |
| DELETE | `/api/research-list/{id}` | 软归档并停止活跃规则，不删除证据 |

### 跟踪工作台

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/tracking/workbench` | 今日待处理摘要、列表、排序和下一检查时间 |
| GET | `/api/tracking/{id}/workspace` | 同一ResearchItem下计划、规则、结果、事件、行动项、复盘聚合 |
| PATCH | `/api/tracking/{id}` | 只修改允许的跟踪方式/模拟信息，不绕过计划 |
| POST | `/api/tracking/{id}/complete` | 完成跟踪并幂等创建复盘任务 |
| DELETE | `/api/tracking/{id}` | 软归档，停用规则与开放行动项 |

现有`POST /api/tracking`先标记deprecated并要求research_item_id；过渡期仍响应，但不再调用`_ensure_research_item`。最终只保留`ResearchItem/start-tracking`为用户入口。

### 预警、结果、行动与复盘

| 方法 | 路径 | 用途 |
|---|---|---|
| GET/POST | `/api/research-list/{id}/alert-rules` | 查询/创建盘后规则 |
| PATCH/DELETE | `/api/alert-rules/{id}` | 修改、暂停或软停用本人规则 |
| GET | `/api/alerts` | 查询已触发提醒 |
| POST | `/api/alerts/{id}/acknowledge` | 确认提醒 |
| POST | `/api/alerts/{id}/resolve` | 解决提醒 |
| POST | `/api/alerts/{id}/convert-to-review` | 幂等创建复盘任务 |
| POST | `/api/research-list/{id}/outcome-tracking` | 手工项显式开始结果跟踪 |
| DELETE | `/api/outcome-tracking/{id}` | 停止后续结果任务，保留历史 |
| GET | `/api/action-items` | 今日/逾期待办 |
| POST | `/api/action-items/{id}/resolve` | 处理事项 |
| GET/POST | `/api/research-list/{id}/reviews` | 读取或保存复盘 |
| GET | `/api/research-list/{id}/events` | 统一研究事件流 |

盘后运行使用内部受限入口或Worker命令，不对普通用户暴露全局回填：`run_key=after_close:{session_date}:{data_version}`。

### 通用响应要求

所有写请求校验当前用户对ResearchItem的所有权，支持幂等键、明确409状态冲突、422规则错误和统一data_status。返回`research_item_id,request_id,data_as_of,current_stage,next_action`。列表分页；正式路径不回退预览数据。

## 2. 数据迁移策略

### Phase A：Expand

1. 新建ObservationPlan、AlertRule、AlertEvaluation、AlertEvent、OutcomeTracking、OutcomeMilestone、ResearchActionItem。
2. 为ReviewTask/ReviewRecord/ResearchItemEvent新增nullable ResearchItem与证据字段。
3. 暂不删除TrackingRiskAlert/TrackingEvent及兼容结果字段。
4. 创建部分唯一索引：current plan、active alert dedupe、active outcome tracking、action dedupe。

### Phase B：Migrate

1. 迁移前只读审计并备份；输出逐表count和哈希证据。
2. 由TrackingRecord反查并回填Review/风险/事件的research_item_id；不一致进入隔离清单，不猜测。
3. 对7条活跃ResearchItem建立计划状态：有效理由→draft；4条空/单字符理由→needs_supplement。原文保存，不填充新理由。
4. 现有TrackingRecord生成最小兼容ObservationPlan草稿，但不得自动标记confirmed；已在跟踪的历史记录标记`legacy_plan_pending_confirmation`，不停止现有记录。
5. 现有系统候选跟踪链接共享V2结果；手工跟踪不自动创建OutcomeTracking。
6. 将TrackingRiskAlert映射为AlertEvent/ActionItem，只迁移可追溯证据；不创建虚假AlertRule。

### Phase C：Dual read/write

1. 新API写新对象并双写兼容事件。
2. 页面优先读聚合V2契约；旧记录通过adapter显示“计划待补充”。
3. 盘后Worker影子运行至少5个完整交易日，只记录评估，不通知用户；比较规则、数据日期与幂等结果。
4. Feature Flag按内部用户→小比例用户→全部用户开放。

### Phase D：Contract（独立发布）

满足零孤立、零跨用户引用、全部活跃Tracking可关联ResearchItem后，才把`tracking_records.research_item_id`改为NOT NULL并移除API自动创建路径。停止旧事件写入；旧字段仍保留一个发布周期。不可安全降级的迁移使用前向修复，不虚构downgrade。

## 3. WP-01依赖矩阵

| 规划任务 | 是否依赖WP-01 | 依赖内容 | 未完成时如何处理 |
|---|---|---|---|
| 理由质量与观察计划 | 否 | 无金融计算依赖 | 可先实现，但不启动结果/预警 |
| ResearchItem唯一对象约束 | 部分 | 现有孤立跟踪审计 | 只expand和报告，不执行NOT NULL contract |
| 研究清单新信息架构 | 部分 | 来源与候选V2状态 | 候选参考显示“底层验证待完成” |
| Tracking启动门禁 | 否 | 计划确认事务 | 可独立实现 |
| 交易日下一检查时间 | 是 | confirmed A股交易日历 | 返回unavailable并禁止猜自然日 |
| 次日/T+3/T+5/T+10里程碑 | 是 | V2收益协议、目标日、缺失值 | 不创建或保持pending，不回填0 |
| 系统候选历史参考 | 是 | V2样本协议、候选快照 | 门禁未过则隐藏统计，保留说明 |
| 价格/量能盘后预警 | 是 | 完整日线、成交量/额单位、data_as_of | Evaluation记data_unavailable，不触发提醒 |
| 换手率预警 | 是 | 换手率来源与单位验证 | 未验证前能力禁用 |
| MA/新高低/结构转弱 | 是 | 完整交易日序列与方法版本 | 缺样本返回sample_insufficient |
| 到期行动项与复盘任务 | 是 | 目标交易日和结果状态 | 仅用户主动完成可建任务；自动到期暂停 |
| 手工OutcomeTracking | 是 | 用户级起点和V2协议 | Feature Flag关闭 |
| 策略绩效排除 | 是 | source/comparable契约 | 所有手工任务默认排除，不能改为计入 |

WP-01实施门禁：当前schema head；交易日历截止满足目标日期；V2非available收益全为NULL；候选/手工来源无污染；正式与预览隔离；全量回归通过；生产PostgreSQL重复验证。

## 4. 实施工作包

### WP-RA-01：契约与理由质量（低金融风险）

结构化理由校验、current_stage/next_action只读聚合、ObservationPlan expand迁移、研究清单计划抽屉和专项测试。暂不创建预警/结果。

### WP-RA-02：跟踪入口收口与对象完整性

实现plan confirm→start tracking事务；禁止无ResearchItem跟踪；迁移适配旧跟踪；研究清单主动作切换；跟踪页移除直接输入股票入口。

### WP-RA-03：盘后预警事实层

AlertRule/Evaluation/Event、确定性规则库、after-close run、幂等与数据新鲜度门禁；先影子运行，第一版只支持冻结的日线规则。

### WP-RA-04：Outcome、行动项与复盘

用户级OutcomeTracking、里程碑、ResearchActionItem、Review关联ResearchItem、统一事件流、手工项显式启动和策略绩效隔离。

### WP-RA-05：工作台切换与发布

研究清单和我的跟踪最终信息层级、四视口、通知摘要、兼容字段退场、PostgreSQL迁移演练、灰度与监控。不得与前三个工作包同时大爆炸发布。

## 5. 回滚

- 每个阶段使用独立迁移和Feature Flag。
- Expand阶段回滚应用代码无需删表；新表保留。
- 双写异常时关闭新入口，继续旧读路径，保留新事件供审计。
- 盘后规则异常暂停run和通知，不删除Evaluation/Event。
- Contract阶段必须先备份并验证旧版本仍能读取当前schema；NOT NULL失败采用前向修复。
