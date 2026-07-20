# 全市场数据可用性契约

`GET /api/stocks/availability` 是只读的全市场可用性台账，默认按 `Stock.status=ACTIVE` 统计 A 股与港股证券。它不修改评分、行情或财务数据，也不把演示数据混入正式结果。

每只证券只归入一个 `availability_status`：`full_fundamental`、`partial_fundamental`、`price_driven`、`insufficient`、`not_scored`、`no_price`、`stale`、`calculation_failed` 或 `unsupported_market`。

批次口径为最新 `real_calculated` 评分日期；`current_batch_security_count` 是该批次有评分的证券数，`record_counts` 同时提供记录数和去重后的证券数。逐证券条目带有行情、估值、财务、技术、评分日期、`batch_id`、完整度、缺失字段和失败原因。当前实现的 `valuation_as_of` 使用最新行情快照日期，因为现有库没有独立估值快照表；这点在发布验收报告中明确标注。
