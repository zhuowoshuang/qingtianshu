# 研究信号与个股评分库数据真实性审计报告

- 审计日期：2026-07-08
- 审计范围：stock_scores / trade_signals / stocks / daily_prices / financial_metrics
- 审计方式：只读数据库统计，不批量删除、不重跑管线、不改权重阈值

## 一、评分数据（stock_scores）

| 指标 | 值 |
|---|---|
| 总记录数 | 5850 |
| score_source=real_calculated | 5150 |
| score_source=quick_seed_demo | 700 |
| 最新 score_date | 2026-07-08 |
| 最新批次总数 | 4757 |
| 最新批次 distinct stock_id | 4757 |
| 最新批次重复 stock_id 数 | 0 |
| 空 total_score | 0 |
| 空 reason_summary | 0 |
| 非法 total_score<0 | 0 |
| 非法 total_score>100 | 0 |
| 全表(stock_id+score_date+score_source)重复组数 | 0 |

### rating 分布

| rating | 数量 |
|---|---|
| BUY | 91 |
| ADD | 337 |
| WATCH | 4505 |
| REDUCE | 466 |
| SELL | 451 |

### market 分布

| market | 数量 |
|---|---|
| A_SHARE | 5760 |
| HK | 90 |

## 二、信号数据（trade_signals）

| 指标 | 值 |
|---|---|
| 总记录数 | 5487 |
| 最新 signal_date | 2026-07-08 |
| 最新批次总数 | 4757 |
| 最新批次 distinct stock_id | 4757 |
| 最新批次重复 stock_id 数 | 0 |
| 空 signal_strength | 0 |
| signal_strength 范围 | 0–5 |
| 全表(stock_id+signal_date+signal_type)重复组数 | 0 |

### signal_type 分布

| signal_type | 数量 |
|---|---|
| BUY | 7 |
| ADD | 274 |
| WATCH | 4303 |
| REDUCE | 466 |
| SELL | 256 |
| DATA_INSUFFICIENT | 181 |

### signal_source 分布

| signal_source | 数量 |
|---|---|
| real_calculated | 5150 |
| quick_seed_demo | 337 |

## 三、正向信号契约确认

经核查 `backend/app/api/signals.py` 与 `backend/app/services/signal.py`：

- **正式研究信号（formal）** 定义：`signal_source=real_calculated` 且 `signal_type ∈ {BUY, ADD, WATCH}`（接口默认 `include_demo=False` 时过滤 `signal_type.in_(["BUY","ADD","WATCH"])`）。
- **风险观察样本（risk）** 定义：`signal_type ∈ {REDUCE, SELL, DATA_INSUFFICIENT}` 或 `total_score < 55`（来自 diagnostics）。
- **正向信号真实定义**：BUY + ADD（高关注/增强关注）。WATCH 属正式研究信号但为"持续观察"，非正向强信号。
- **不把 REDUCE/SELL 当正向**：接口与前端均严格区分，风险样本单独分区。

## 四、风险发现

| 风险 | 说明 | 本轮处理 |
|---|---|---|
| quick_seed_demo 混入 | 评分 700 条、信号 337 条属演示来源，与真实 5150 条共存 | 只报告+展示层过滤（接口默认 `score_source=real_calculated`），不删库 |
| 信号 signal_strength 范围 0–5 | 含 0 值，最低档属 DATA_INSUFFICIENT/部分 WATCH，契约允许 | 不处理 |
| HK 评分仅 90 条 | 真实数据覆盖有限，港股评分少 | 不处理（不重新抓取） |

## 五、结论

- 真实评分 5150、真实信号 5150 均无重复、无非法值、无空值。
- 最新批次 2026-07-08 全覆盖 4757 只 A 股，无同批次重复。
- quick_seed_demo 演示数据混入但已通过接口默认过滤隔离，不进入用户可见展示。
- rating/signal_type 分布合理（WATCH 占多数符合"持续观察"契约，BUY/ADD 少量符合"高关注"契约，REDUCE/SELL 属风险观察）。
