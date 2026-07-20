# 正式研究状态契约

正式用户界面只显示以下五种状态，不表达交易动作：

| 状态 | 用户文案 | 研究含义 |
| --- | --- | --- |
| `priority_research` | 重点研究 | 数据满足当前研究筛选条件，仍不构成交易建议 |
| `observe` | 持续观察 | 适合持续跟踪，不能解释为买入或持仓 |
| `risk_review` | 风险观察 | 存在风险或弱信号，需要复核 |
| `data_limited` | 数据不足 | 缺失字段或完整度不足，不形成正式结论 |
| `not_available` | 暂不可用 | 当前批次没有可追溯结果 |

正式 API 使用 `research_status`、`research_status_label` 和 `signal_scope=research_only`。历史 `BUY`、`ADD`、`WATCH`、`REDUCE`、`SELL` 仅作为内部兼容值保留，不作为正式用户输出字段。

正式用户路径不返回 `position`、`entry_price`、`target_price`、`stop_loss`、`holding_period` 等交易执行字段。评分和信号仍需同时携带数据状态、计算模式、批次、日期、来源、完整度和方法版本。
