# 数据时间与快照契约

核心API分别返回：`research_date`、`signal_date`、`market_data_as_of`、`financial_data_as_of`、`valuation_data_as_of`、`score_data_as_of`、`generated_at`。

快照状态：

- `aligned`：关键时点一致。
- `partially_aligned`：存在已披露、可解释的滞后。
- `stale`：任一必要数据超过业务允许滞后。
- `inconsistent`：缺少市场或评分时点，无法组合成研究快照。

驾驶舱缓存键必须包含绑定数据库和四类数据日期。TTL只控制计算频率，不证明缓存仍对应当前数据。响应必须同时返回命中状态、缓存生成时间、缓存数据日期和 `snapshot_alignment_status`。新行情或新评分日期出现后，日期签名变化，旧键自然失效。

时点不齐时，用户层提示：“当前使用最近一次可用数据快照，部分数据时点不完全一致。”禁止无提示地把旧行情、旧估值与新评分拼成今日结论。
