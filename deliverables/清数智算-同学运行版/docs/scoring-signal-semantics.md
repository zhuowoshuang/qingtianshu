# 评分与信号语义映射

本轮统一口径为研究用途，`signal_scope` 固定为 `research_only`。底层历史枚举 `BUY/ADD/WATCH/REDUCE/SELL` 保留兼容，但正式用户语言不再表达交易执行。

| 条件 | calculation_mode | 用户标签 | 信号范围 | 建议仓位 |
| --- | --- | --- | --- | --- |
| 财务、估值、技术和行情均有可追溯输入 | full_fundamental | 重点研究 | 研究观察 | 仅允许内部研究计算，API 不构成交易建议 |
| 有财务输入但估值或技术输入不完整 | partial_fundamental | 重点研究/持续观察 | 研究观察 | 0 |
| 只有行情或技术输入 | price_driven | 持续观察 | 研究观察 | 0 |
| 无价格、演示、未知来源 | insufficient/demo/unknown | 数据不足 | 不生成正式研究信号 | 0 |

评分仍使用 0-100 总分，维度上限为质量 30、估值 20、成长 20、趋势 20、风险 10。原始评级枚举兼容阈值为 `BUY >= 85`、`ADD >= 75`、`WATCH >= 65`、`REDUCE >= 50`、否则 `SELL`。但前端 API 的 `display_label` 统一映射为：BUY/ADD -> 重点研究，WATCH -> 持续观察，REDUCE/SELL -> 风险观察，数据不足 -> 数据不足。

信号不得仅因行情分数达到低门槛就表达 BUY/ADD：非完整基本面模式不会生成 BUY/ADD；评分评级与趋势条件冲突时降级为 WATCH。策略有效性和实盘链路尚未验证，禁止据此宣称策略有效或可实盘。
