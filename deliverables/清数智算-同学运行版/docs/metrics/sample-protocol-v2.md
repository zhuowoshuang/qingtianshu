# 历史样本协议 V2

当前算法使用“该股历史滚动窗口样本”，没有执行因子条件桶或相似信号匹配，因此不得称为“相似条件”“相同条件”或“同类信号”。

每组样本保存：`sample_type`、`symbol_scope`、`condition_definition`、`sample_start_date`、`sample_end_date`、`raw_window_count`、`valid_sample_count`、`overlapping_sample_count`、`independent_batch_count`、`minimum_required`、`maturity_status`、`return_protocol_version` 和 `sample_protocol_version`。

股票级窗口允许重叠，但必须显式披露重叠数量。`independent_batch_count` 只按候选批次计算；同一批次五只股票仍是一批，不能冒充五个独立策略证据。

最低有效样本为30。低于门槛时，P20/P50/P80和正值样本占比均为 `null`，`maturity_status=insufficient`。滚动窗口样本量不能替代跨批次策略验证的独立批次数。
