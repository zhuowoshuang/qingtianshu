# A股合资格股票池契约

版本：`a_share_universe_v1`；历史截止日：`2026-07-15`。

正式证券事实来源是 `a_share_universe_snapshots`。快照由官方A股证券清单、证券类型、市场、上市可验证日期、截止日和提供方代码映射共同确定。六位数字代码只用于格式检查，不能单独证明证券资格。

四个股票池必须分别命名：

- `official_active_universe`：官方源当前列出的A股普通股。
- `cutoff_eligible_universe`：在截止日已有可验证上市事实、属于A股普通股且状态合格的证券。
- `market_data_covered_universe`：合资格证券中在截止日存在有效日线的证券。
- `metric_eligible_universe`：满足某一具体指标最低字段和窗口要求的证券；必须按指标单独计算。

覆盖率必须返回 `numerator`、`denominator`、`universe_name`、`data_as_of`、`missing_count`、`exclusion_count` 和 `reason_breakdown`。分母为零时比例为 `null`。

当前对账：旧补数任务的5544只是旧库中六位数字且标成ACTIVE的候选集合；其中23个不在官方当前活跃清单，同时官方清单新增8个截止日不可验证证券，净差15。官方当前活跃5529中，8个没有截止日前上市/行情证据，因此截止日合资格5521。合资格池中5518只拥有2026-07-15日线；旧报告的5519还包含已不合资格的000847，不得作为正式覆盖分子。

行情失败不会把证券从合资格分母移除。证券必须保留并记录 `missing_at_cutoff` 或 `provider_fetch_failed`，等待补数。
