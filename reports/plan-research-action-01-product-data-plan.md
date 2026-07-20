# PLAN-RESEARCH-ACTION-01 产品与数据总体规划

## 1. 成功定义

用户围绕同一个ResearchItem完成：加入研究→补全并确认观察计划→主动开始跟踪→盘后规则检查→处理预警/到期事项→记录复盘→完成或归档。手工研究项不自动产生候选统计或结果；所有提醒只表达研究复核，不表达交易指令。

## 2. 总体用户流程

### 系统候选

```text
今日候选
→ 创建/复用ResearchItem
→ 冻结候选来源与系统理由草稿
→ 理由质量检查（草稿不等于用户确认）
→ 用户填写并确认ObservationPlan
→ 主动作变为“开始跟踪”
→ 创建TrackingRecord及用户选择的AlertRule/OutcomeTracking
→ 盘后检查
→ 触发ResearchActionItem
→ 用户确认/转复盘/解决
→ 保存ReviewRecord
→ ResearchItem完成或归档
```

### 手工添加

```text
全市场研究库/研究清单
→ 创建/复用ResearchItem(source=user_added)
→ 不绑定candidate_batch/item
→ 不显示候选历史统计
→ 补充并确认ObservationPlan
→ 选择“仅观察”或“开始结果跟踪/转为模拟跟踪”
→ 只有显式选择结果跟踪后创建OutcomeTracking
→ 永久标记excluded_from_strategy_performance=true
```

### 预警与复盘

```text
正式日线流水线完成
→ after-close批次读取当日完整数据
→ 按AlertRule确定性计算
→ 幂等写AlertEvent与ResearchActionItem
→ 更新下一检查时间
→ 用户处理事项
→ 结果到期/规则触发/主动完成时创建ReviewTask
→ 用户保存ReviewRecord
→ 关闭相关行动项，保留完整事件证据
```

## 3. 页面职责与交互

### 研究清单

顶部摘要只保留：研究对象、计划待补充、计划已完成、跟踪中、待处理、待复盘。

列表列：股票、来源、研究理由质量、计划状态、当前阶段、下一动作、计划复盘日、跟踪状态。系统候选才显示“系统候选历史参考”入口；手工项显示固定说明，不渲染收益占位和周期结果。

每行唯一主动作：

| 条件 | 主动作 |
|---|---|
| 无计划/理由无效 | 设置观察计划 |
| 计划草稿 | 继续完善计划 |
| 计划已确认、未跟踪 | 开始跟踪 |
| 跟踪中且有行动项 | 处理提醒 |
| 到期待复盘 | 记录复盘 |
| 已完成 | 查看复盘 |

观察计划抽屉包含关注原因、等待确认、失效条件、计划交易日周期、计划复盘日期、跟踪方式、预警开关与规则、用户备注。系统候选理由只能一键带入草稿区，用户必须主动确认。

### 我的跟踪

第一屏为“今日待处理”：已触发预警、今日/逾期复盘、结果待回填、数据异常。其后才是跟踪列表。

列表列：股票、正在等待、预警摘要、下一检查/处理时间、结果跟踪状态、当前行动。未启动OutcomeTracking时不显示T+3/T+5/T+10占位。

选中股票后统一切换并清空旧请求状态，再加载：观察计划、规则列表、最近盘后检查、结果时间线、事件、待办和复盘。详情主动作由服务端`next_action`决定，前端不自行推导冲突状态。

不再提供“输入股票直接加入跟踪”。入口只允许选择当前用户已有且计划已确认的ResearchItem，或引导返回研究清单设置计划。

## 4. 目标数据模型

### ObservationPlan（新增）

核心字段：`id,user_id,research_item_id,version,status,attention_reason,waiting_for,invalidation_condition,planned_horizon_sessions,planned_review_date,tracking_mode,alerts_enabled,user_note,system_reason_draft,user_confirmed_at,created_at,updated_at`。

- status：draft/confirmed/superseded。
- 每个ResearchItem只允许一条current版本；修改已确认计划创建新版本或记录版本号，不覆盖历史确认内容。
- `system_reason_draft`与`attention_reason`分离，禁止系统理由自动成为用户理由。

### TrackingRecord（演进）

- `research_item_id`最终改为NOT NULL。
- 候选引用从ResearchItem/SourceEvent派生，客户端不再自由提交。
- 仅允许从已确认ObservationPlan启动。
- 类型：watch/simulated_position/manual_position；不表达真实券商持仓。
- 生命周期：active/completed/archived，沿用现有字段。

### AlertRule（新增）

字段：`id,user_id,research_item_id,tracking_record_id,rule_type,metric,operator,threshold_value,secondary_value,lookback_sessions,multiplier,check_frequency,status,last_checked_at,last_data_as_of,next_check_at,last_triggered_at,rule_version,dedupe_key,created_at,updated_at`。

第一版`check_frequency`固定after_close。规则类型覆盖指定价、涨跌幅、N日均量倍数、成交额、换手率、MA5/10/20穿越、N日收盘新高/新低、收盘结构转弱、计划/结果到期。所有指标由代码计算。

### AlertEvaluation与AlertEvent（新增）

- Evaluation记录规则、交易日、数据版本、输入值、结果、不可算原因、耗时和批次，唯一键`rule_id+data_as_of+rule_version`。
- Event只在触发时写入，保存触发值、阈值、证据、状态(open/acknowledged/resolved)、幂等键。
- 现有TrackingRiskAlert保留兼容读取，后续映射到AlertEvent/ActionItem，不在首个迁移中删除。

### OutcomeTracking（新增）

用户级结果任务，区别于候选共享的RealizedOutcome。字段：`user_id,research_item_id,tracking_record_id,source_type,start_mode,start_signal_date,entry_method,entry_date,entry_price,protocol_version,status,excluded_from_strategy_performance,created_at,stopped_at`。

其周期明细OutcomeMilestone：`outcome_tracking_id,horizon,target_session_date,status,realized_outcome_id,actual_return,unavailable_reason,data_as_of,calculated_at`。

- 系统候选可链接V2 RealizedOutcome。
- 手工项必须显式启动，使用启动时冻结的协议和日期，永远排除策略绩效。
- 未启动时UI显示“尚未开始结果跟踪”，不创建四条not_applicable记录。

### ReviewTask/ReviewRecord（演进）

新增非空`research_item_id`，保留`tracking_id`。ReviewTask增加`trigger_type,source_object_type,source_object_id,due_session_date,priority`；ReviewRecord增加`hypothesis_snapshot,evidence_observed,deviation_reason,invalidation_triggered,reusable_lesson,next_status`。历史结论原文不覆盖。

### ResearchEvent（统一事件流）

以ResearchItemEvent演进为ResearchEvent：补`user_id,tracking_record_id,object_type,object_id,event_time,event_source,evidence_json,dedupe_key`。TrackingEvent先双写并通过适配器合并读取，稳定后再停止旧表写入。

### ResearchActionItem（新增）

字段：`user_id,research_item_id,tracking_record_id,action_type,status,priority,due_at,title,description,source_object_type,source_object_id,dedupe_key,resolved_at`。由计划缺失、预警触发、结果到期、回填缺失、复盘到期或数据异常产生；是“今日待处理”和`next_action`的事实源。

## 5. 状态机

不强行把所有含义塞入`research_status`。对外组合状态由以下正交状态计算：

- Research生命周期：active/completed/archived。
- Plan：missing/draft/confirmed/needs_supplement。
- Tracking：not_started/active/completed/archived。
- Outcome：not_started/waiting/pending_backfill/available/unavailable/stopped。
- Action：none/open/overdue/resolved。
- Review：not_required/pending/completed。

服务端统一返回`current_stage`与`next_action`：plan_required、plan_draft、ready_to_track、tracking、action_required、pending_review、completed、archived。前端只映射中文，不重复实现业务推导。

## 6. 理由质量规则

确定性校验并返回`quality_status + reason_codes`，原文永远保留：

- trim后为空、仅数字/标点、单字符；
- 等于股票名或行业名；
- 命中低信息词（看看/上涨/下跌等）；
- 缺少可观察对象或判断依据时标记needs_supplement，不自动扩写。

旧数据只批量标记，不自动生成替代文本。系统候选理由进入`system_reason_draft`，用户确认后另存`attention_reason`。

## 7. 盘后执行架构

正式数据流水线成功且交易日状态confirmed_open后，创建`after_close_alert_run`。执行顺序：数据新鲜度门禁→加载启用规则→批量读取日线/技术字段→确定性评估→幂等事件/行动项→结果里程碑回填→复盘任务→汇总通知。

记录run_id、request_id、data_as_of、data_version、状态、阶段、计数、错误和耗时；失败可重试，规则级错误不阻断全部规则。Redis只用于调度和锁，数据库是任务与结果事实源。页面只称“收盘后检查”。

## 8. 明确不做

不做盘中实时、分钟行情、自动交易、仓位/目标价、券商连接、模型预测、通用历史窗口冒充候选样本、手工研究污染策略统计。
