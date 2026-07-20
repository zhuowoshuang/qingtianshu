# concepts 概念板块扩充评估

> 2026-07-06 · 仅评估，不执行回填，不 apply

## 1. 现状

`backend/app/services/data_provider/concept_mapping.json`：**69 个 symbol** 有本地概念映射，全市场 8366 symbol 覆盖率 **0.8%**。

机制（`backend/app/services/strategy_pool.py::_concept_fields`）：
- 有映射 → `concepts=["白酒","消费龙头"]`，`conceptSource=local_mapping`
- 无映射 → `concepts=[]`，`conceptSource=unavailable`，`missingFields` 含 `concepts`
- **非实时数据源**，禁止标 realtime，禁止请求外部接口获取

页面展示：有 concepts 显示「概念板块：白酒、消费龙头（来源：本地映射）」；空显示「概念板块：待接入」。

## 2. 候选扩充路径

### 2.1 手工扩充 local_mapping（零依赖，立即可行）

- **方式**：按行业反向映射。`stocks.industry` 已有 5396/8366 覆盖，可按 industry → concept 批量映射
- **示例**：industry="证券" → concepts=["证券","金融服务"]；industry="银行" → concepts=["银行","金融"]
- **投入**：1 个 Python 脚本，读 stocks.industry，按规则字典补 concept_mapping.json
- **收益**：覆盖率 0.8% → ~64%（跟随 industry 覆盖），无新增外部依赖
- **风险**：行业→概念是粗映射，不精准（如"白酒"和"家电"都属"消费"但概念不同）
- **合规**：conceptSource 保持 `local_mapping`，不谎称 realtime

### 2.2 AData 概念接口（`scripts/smoke_adata_api.py` 已有探针）

- **方式**：调 AData `stock_board_concept_name` + `stock_board_concept_name_cons` 拿概念板块成分股
- **字段**：真实概念板块（如"白酒概念"、"光伏概念"），比行业→概念精准
- **频次**：AData 免费但限流（每日约 100 次），全市场 8366 symbol 需分批
- **现状**：`smoke_adata_api.py` 已存在但未集成到 enrich 流程
- **收益**：覆盖率可达 ~90%，概念精准
- **风险**：AData 稳定性差（爬虫源），需 circuit breaker + 缓存
- **合规**：conceptSource 应改为 `adata_live` 或 `adata_cached`，区分 local_mapping

### 2.3 同花顺 iFinD（已有 token，未验证）

- **字段**：同花顺概念板块接口，精准且稳定
- **频次**：商业授权，频次充足
- **现状**：`IFIND_AUTH_TOKEN` 已在 .env 配置但未验证可达
- **收益**：覆盖率 ~95%，概念精准且稳定
- **风险**：商业授权风险 + token 有效性未验证

### 2.4 Tushare `stock_basic` + `concept_detail`

- **方式**：Tushare 有 `concept` 接口（概念板块分类）+ `concept_detail`（成分股）
- **频次**：免费档 1次/分钟，全市场概念板块约 300 个，需 5 小时
- **现状**：Tushare token 已有但 daily_basic 限流严重，concept 接口频次未测
- **收益**：覆盖率 ~85%，概念精准
- **风险**：Tushare 限流，需排队

## 3. 推荐路径

| 优先级 | 方案 | 投入 | 收益 | 风险 |
|---|---|---|---|---|
| **P0** | 手工扩充 local_mapping（按 industry 反向映射） | 1 脚本，免费 | 0.8% → ~64% | 概念不精准 |
| P1 | AData 概念接口集成 | 已有探针，免费 | ~90%，精准 | 稳定性差，需 circuit |
| P2 | Tushare concept 接口 | 免费，限流 | ~85%，精准 | 5 小时排队 |
| P3 | 同花顺 iFinD 验证 | 已有 token | ~95%，精准稳定 | 商业授权 |

**最小可行路径**：先 P0（按 industry 反向映射，立即提升到 64%，满足页面基本展示）→ P1（AData 精准化，按需补核心股票）。

## 4. P0 实施草案（下一轮可执行）

```python
# backend/scripts/enrich_concept_mapping_from_industry.py
# 读 stocks.industry，按 INDUSTRY_TO_CONCEPTS 字典补 concept_mapping.json
# 不覆盖已有映射，只补缺失
# dry-run 默认，--apply 才写
INDUSTRY_TO_CONCEPTS = {
    "证券": ["证券", "金融服务"],
    "银行": ["银行", "金融"],
    "保险": ["保险", "金融"],
    "房地产开发": ["房地产", "基建"],
    "白酒": ["白酒", "消费龙头"],
    # ...按 normalize_industry 映射表对齐
}
```

## 5. 本轮不做的事

- 不执行扩充脚本
- 不引入 AData 集成
- 不验证 iFinD token
- concept_mapping.json 保持现状（69 symbol）

## 6. 当前 /pools 展示页 concepts 覆盖率修正（2026-07-06 probe 确认）

**重要发现**：虽然全库 concept_mapping 覆盖率只有 0.8%，但当前 `/api/strategy-pools` 展示页 concepts 覆盖率已达 **100%**：

| 类别 | concepts 覆盖 | 备注 |
|------|-------------|------|
| READY items | **3/3 = 100%** | 方案1(002027 分众传媒) + 方案4(000001 平安银行, 002142 宁波银行) |
| allItems | **3/3 = 100%** | 当前仅 READY 方案有 item |
| riskItems | **50/50 = 100%** | 风险观察池全部在概念映射中 |

**P0 对当前 /pools 展示页零增益**：industry 反向映射扩充 concepts 不会增加 `/pools` 当前入池标的的概念标签覆盖。P0 的价值在于全市场观察库和未来更多候选标的，不是当前 /pools 页面的瓶颈。

**P0 暂缓决策**：
- ✅ P0 暂缓，不作为下一轮优先任务
- ✅ 当前 priority: 个股 K 线分析页 > iFinD/turnover_rate 数据源 > concepts P0
- ⚠️ 未来如果 `/pools` 入池标的从 3 只扩展到更多（方案2/3 READY 后），concepts P0 优先级自动提升

## 7. 验收标准（下一轮执行时）

1. `concept_mapping.json` symbol 数量 > 69（P0 后应 > 5000）
2. `/api/strategy-pools` 返回 items 中 `concepts.length > 0` 占比 > 50%
3. 前端 `/pools` 页面「概念板块：待接入」占比 < 50%
4. `conceptSource` 不谎称 realtime，扩充后仍标 `local_mapping` 或 `adata_cached`
