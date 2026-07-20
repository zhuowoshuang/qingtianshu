# 策略股票池页面接口契约（strategy-pool-contract）

> 版本：2026-07-03 · 真实接口驱动，禁止预设股票

## 1. 主接口

`GET /api/strategy-pools`

- 后端路由：`backend/app/api/strategy_pool.py`
- 后端服务：`backend/app/services/strategy_pool.py::build_strategy_pools`
- 前端 service：`frontend/src/lib/api.ts::getStrategyPools`
- 前端页面：`frontend/src/app/pools/page.tsx`（路由 `/pools`）

参数：`scheme_limit`（每方案最大标的数，1–50，默认 20）。

返回结构：

```json
{
  "meta": {
    "dataMode": "real_calculated" | "partial" | "unavailable",
    "batchDate": "YYYY-MM-DD" | null,
    "updatedAt": "string | null",
    "message": "string",
    "realScoreCount": number
  },
  "schemes": [
    {
      "schemeId": "string",
      "schemeName": "string",
      "schemeDescription": "string",
      "status": "READY" | "PARTIAL" | "NOT_READY",
      "sourceStatus": {...},
      "items": [StrategyPoolItem],
      "missingFields": [string]
    }
  ],
  "allItems": [StrategyPoolItem],
  "riskItems": [StrategyPoolItem],
  "sourceStatus": {...}
}
```

每个 `StrategyPoolItem`：

```json
{
  "symbol": "string",
  "name": "string",
  "score": number | null,
  "rating": "string | null",
  "poolLogic": "string | null",
  "riskReminder": "string | null",
  "reasonSource": "string",
  "industry": "string | null",
  "sector": "string | null",
  "concepts": [],
  "status": "观察 | 重点跟踪 | 等待确认 | 风险观察 | 待生成",
  "detailUrl": "/stocks/{symbol}",
  "sourceStatus": {...},
  "missingFields": [string]
}
```

## 2. 四方案只是分组结构，不是静态股票数据

四个 `schemeId` 仅作为产品分组框架，名称与描述在后端 `SCHEME_DEFINITIONS` 中定义，**不含任何股票 symbol / name**。每只股票是否进入某方案，必须由后端基于真实数据库字段筛选。

| schemeId | schemeName | schemeDescription |
|---|---|---|
| `profit_leader_watch` | 高盈利龙头观察 | 按 ROE / 质量分筛选的龙头观察样本 |
| `dividend_core_asset` | 低估值高分红核心资产 | 按 PE/PB 与股息率筛选的低估值高分红样本 |
| `broker_elasticity` | 券商弹性增强 | 按行业字段识别证券方向 + 趋势分 + 成交活跃度 |
| `policy_low_repair` | 政策预期低位修复 | 按行业字段识别地产/政策方向 + 估值低位 + 趋势/风险 |

## 3. 每个方案的真实筛选条件（保守版）

### 3.1 高盈利龙头观察
- `StockScore.quality_score >= 15`
- `FinancialMetric.roe IS NOT NULL AND roe >= 12`（最新一期财务）
- `DailyPrice.pe IS NOT NULL`（有估值字段辅助）
- 字段不足 → `items=[]`，`missingFields=["quality_score","roe","valuation"]`

### 3.2 低估值高分红核心资产
- `StockScore.valuation_score >= 8`
- `DailyPrice.pe IS NOT NULL AND 0 < pe <= 25`
- `DailyPrice.dividend_yield IS NOT NULL AND dividend_yield > 0`
- 字段不足 → `items=[]`，`missingFields=["dividendYield","valuation","assetQuality"]`

### 3.3 券商弹性增强
- `Stock.industry` 含「证券」关键词（按行业字段，不按股票名称）
- `StockScore.trend_score >= 8`
- `DailyPrice.turnover_rate IS NOT NULL`
- 字段不足 → `items=[]`，`missingFields=["industry","turnover","marketBeta"]`

### 3.4 政策预期低位修复
- `Stock.industry` 含「房地产/地产/建筑/建材/基建/银行」之一
- `DailyPrice.pe IS NOT NULL AND pe <= 20`
- `StockScore.trend_score >= 6 OR StockScore.risk_score >= 5`
- 字段不足 → `items=[]`，`missingFields=["industry","valuation","trend"]`

规则保守：字段不足时**不强行填股票**，方案置为 `NOT_READY`。

## 4. 当前 READY / PARTIAL / NOT_READY 状态

由后端运行时计算，前端不预设。一般情况：

- 数据库无 `real_calculated` 评分 → 全部 `NOT_READY`，`meta.dataMode="unavailable"`
- 有真实评分但样本不满足任一方案规则 → 全部 `NOT_READY`，`meta.dataMode="partial"`
- 部分方案有入池标的 → 该方案 `READY`，其余 `NOT_READY`，`meta.dataMode="partial"`
- 四方案全部有入池标的 → 全部 `READY`，`meta.dataMode="real_calculated"`

## 5. poolLogic / riskReminder 来源

4 级优先级（与 `dashboard_cockpit.build_observation_explanation` 对齐）：

1. `StockScore.reason_summary` 含 `|` → 拆分优势/风险，`reasonSource=stock_score_reason_summary`
2. `reason_summary` 单段 → `poolLogic=全文`，`riskReminder=按 rating/signal 保守生成`，`reasonSource=derived_from_reason_summary`
3. 无 `reason_summary` 但有 score → 结构化生成，`reasonSource=derived_from_score_signal`
4. `score=null` → `poolLogic=null`，`riskReminder=null`，`reasonSource=data_incomplete`

禁止：
- 前端硬编码风险提醒
- 后端按 symbol 硬编码风险提醒
- AI 随机生成理由
- 把无依据通用话术包装成真实结论

前端展示规则：
- 有 `poolLogic` 显示真实文本；无 → 显示「入池逻辑待生成」
- 有 `riskReminder` 显示真实文本；无 → 显示「风险提醒待生成」

## 6. sourceStatus 口径

每个层级（顶层 / scheme / item）都有 `sourceStatus`。

| 字段 | 取值 | 含义 |
|---|---|---|
| `source` | `real_calculated` / `database` / `cache` / `stale_cache` / `public_live` / `unavailable` | 数据来源类型 |
| `scope` | `strategy_pool` / `candidate_pool` / `single_stock` / `risk_observation` / `unavailable` | 数据范围 |
| `provider` | `model` / `database` / `unavailable` | 提供方 |
| `updatedAt` | 批次日期字符串 / null | 更新时间 |
| `message` | 文案 | 状态说明 |
| `missingFields` | 字段名数组 | 缺失字段 |

**`candidate_pool` 永远放 `scope`，绝不放 `source`。** 风险观察池 item 的 `scope=risk_observation`。

## 7. missingFields 规则

- `concepts` 始终缺失（DB 无概念列）
- `industry` / `sector` 缺失时加入
- `poolLogic` / `riskReminder` 缺失时加入
- `score` 为 null 时加入
- `pe` / `pb` / `dividend_yield` 缺失时加入
- `updatedAt` 批次日期为 null 时加入
- 方案级 `missingFields` 在 `NOT_READY` 时填该方案所需字段

## 8. 禁止预设股票

- 后端 `SCHEME_DEFINITIONS` 只定义方案名称与描述，**不含任何 symbol / name**
- 前端 `STRATEGY_SCHEME_LABELS` 只定义方案 ID → 中文名映射，**不含任何股票**
- 旧 `poolTypeConfig`（含 quality/undervalued/... 标签）已不在策略池页面使用，仅保留方案 ID → 中文名映射
- 不允许 `STRATEGY_SCHEMES = [{symbol:"000568",...}]`、`DEMO_STRATEGY_STOCKS`、`sampleStocks`、`mockStrategyPool` 等含股票的静态数组
- 验证脚本检查 `hardcoded_sample=true` 必须不存在

## 9. 不构成投资建议

页面副标题：「按策略规则整理候选标的，仅供研究观察，不构成投资建议。」

页面禁止词（验证脚本会检查）：
- 买入推荐 / 正式信号 / 今日买入 / 强烈推荐
- 任何含「买入」「强烈推荐」字样的文案

页面允许词：观察 / 重点跟踪 / 等待确认 / 风险观察 / 研究样本 / 候选标的 / 不构成投资建议。

## 10. 后续需要补的数据

| 缺失项 | 影响 | 优先级 | 接入路径 |
|---|---|---|---|
| `concepts` 实时数据源 | 当前 local_mapping（69 个 symbol），其余 `concepts=[]`+`missingFields` 含 `concepts` | 中 | AData 概念接口或扩充本地映射 |
| `FinancialMetric` 全量回填 | 方案1依赖 ROE | 高 | Tushare fina_indicator |
| `DailyPrice.dividend_yield` | 方案2 NOT_READY，全库 0 条，`notReadyReason=dividend_yield_no_history` | 高 | Tushare daily_basic.dv_ratio（%转小数），需 circuit closed |
| `DailyPrice.turnover_rate` | 方案3 NOT_READY，DB 历史 229859 条全为 0 值，`notReadyReason=turnover_rate_no_history` | 高 | Tushare daily_basic.turnover_rate，需 circuit closed |
| `Stock.industry` 完整性 | 真实评分股票 100% 覆盖，全市场 64% | 中 | Tushare stock_basic（当前限流） |
| `TradeSignal` 真实信号 | 风险观察池依赖 REDUCE/SELL | 中 | 评分链路生成 |

**live 接入约束**（禁止默认请求 Tushare）：
- 必须 `--refresh-live` 显式开关
- circuit 必须 closed/half_open（非 open）
- 每次请求 sleep >= 2 秒
- rows=0 不写
- 当前 circuit 状态：half_open（stock_basic 限流），daily_basic 可尝试但需低频

## 10.1 NOT_READY 精确归因（本轮新增）

方案2/3 NOT_READY 已从模糊 `no_sample_meet_all_conditions` 收敛到精确归因：

| notReadyReason | 含义 | 数据现状 |
|---|---|---|
| `dividend_yield_no_history` | DB 全库无 dividend_yield>0 记录 | 当前命中，方案2 |
| `turnover_rate_no_history` | DB 全库无 turnover_rate>0 记录 | 当前命中，方案3 |
| `dividend_yield_missing` | DB 有数据但最新交易日缺失 | 未命中 |
| `turnover_rate_missing` | DB 有数据但最新交易日缺失 | 未命中 |
| `no_securities_industry` | 真实评分股票无证券行业 | 未命中（有 2 只证券） |
| `no_policy_industry` | 真实评分股票无地产/政策行业 | 未命中（有 9 只） |

**0 值等同缺失**：turnover_rate=0 不认为"有成交活跃度字段"，方案3/方案2 均过滤 0 值。

## 11. reason_summary 编码修复规则

历史 `StockScore.reason_summary` 存在 GBK→UTF-8 误存乱码，表现为：

- `浼樺娍:` （"优势:" 的错位汉字变体）
- `椋庨櫓:` （"风险:" 的错位汉字变体）
- `ä¼˜åŠ¿:` / `é£Žé™©:` （拉丁补充区变体）

修复脚本：`backend/app/commands/repair_reason_summary_encoding.py`

参数：`--dry-run`（默认）/ `--apply` / `--limit` / `--backup` / `--only-real` / `--symbols`

规则：
- dry-run 不写库
- 只修明显编码误存（已知前缀映射），不重写研究内容
- 每次候选修复计算中文可读性评分（中文字符比例 - mojibake 比例），只有明显优于原文才应用
- 修复前必须备份到 `backend/backups/reason_summary_encoding_YYYYMMDD_HHMMSS.json`
- 幂等：已修复文本不含乱码，再次运行 `try_fix` 返回 `changed=False`
- 不可靠修复（修复后仍含乱码）保持原样，仅记录
- 正常中文不二次转码

`strategy_pool.py` 中 `poolLogic`/`riskReminder` 生成时调用 `sanitize_research_text`：
- reason_summary 含乱码 → 返回隐藏文案"原始文本存在编码异常，已隐藏原文"，`reasonSource=data_incomplete`，`missingFields` 含 `reason_summary_encoding`
- 这保证 `/api/strategy-pools` 返回的 poolLogic/riskReminder 不会出现 `浼樺娍` 等乱码

## 12. concepts 当前为 local_mapping

`concepts` 来自本地映射文件 `backend/app/services/data_provider/concept_mapping.json`（15 个 symbol），**非实时数据源**。

- 有映射：`concepts=["白酒","消费龙头"]`，`conceptSource=local_mapping`
- 无映射：`concepts=[]`，`conceptSource=unavailable`，`missingFields` 含 `concepts`
- 禁止标成 realtime
- 禁止请求外部接口获取概念

`missingFields` 只给真正无映射的股票标 `concepts`，不再全量标记。

## 13. dividend_yield 来源字段

- DB 字段：`daily_prices.dividend_yield`（小数，如 0.025 = 2.5%）
- Tushare `daily_basic.dv_ratio`（单位 %，需 `/100` 转小数）
- Tushare `daily_basic.dv_ttm`（TTM 股息率 %）
- 补全脚本：`backend/scripts/backfill_strategy_pool_market_fields.py`
- 来源优先级：DB 已有 > stock_cache valuation 缓存 > 显式 `--refresh-live` 请求 Tushare
- 不允许用 mock；不允许用固定假分红率

## 14. turnover_rate 来源字段

- DB 字段：`daily_prices.turnover_rate`（%）
- Tushare `daily_basic.turnover_rate`（%）
- 补全脚本：`backend/scripts/backfill_strategy_pool_market_fields.py`
- 来源优先级：DB 已有 > stock_cache valuation 缓存 > 显式 `--refresh-live` 请求 Tushare
- 每次 live 请求 sleep >= 2 秒，rows=0 不写

## 15. industryNormalized 规则

`strategy_pool.py::normalize_industry` 有限映射（service 层规范化，不写库）：

| 原始 industry | industryNormalized |
|---|---|
| 证券 / 证券业 / 券商 / 券商信托 | 证券 |
| 银行 | 银行 |
| 白酒 / 饮料制造 | 白酒/消费 |
| 房地产 / 房地产开发 | 房地产 |

- 方案3（券商弹性）用 `industryNormalized == "证券"` 判断
- 无映射则原样返回（不强行猜）
- `item.industrySource` 标注：`database`（Stock.industry 有值）/ `unavailable`（空）
- `missingFields` 区分 `industry`（原始缺失）与 `industryNormalized`（无映射，但不算缺失）

## 16. NOT_READY 不是错误

`NOT_READY` 表示字段不足或规则不满足，**不是错误状态**。每个 NOT_READY 方案必须返回 `notReadyReason` 列表：

| notReadyReason | 含义 |
|---|---|
| `no_real_score` | 无真实评分样本 |
| `score_filter_not_met` | 评分维度不满足门槛 |
| `roe_missing` | ROE 字段缺失（方案1） |
| `valuation_missing` | 估值字段缺失 |
| `dividend_yield_missing` | 股息率缺失（方案2） |
| `no_securities_industry` | 无证券行业股票（方案3） |
| `turnover_rate_missing` | 换手率缺失（方案3） |
| `no_policy_industry` | 无地产/政策行业股票（方案4） |
| `no_sample_meet_all_conditions` | 有部分字段但无样本同时满足所有条件 |

禁止把 NOT_READY 强行改成 READY；禁止用 demo 数据补真实策略池。

## 17. 不构成投资建议

页面副标题：「按策略规则整理候选标的，仅供研究观察，不构成投资建议。」

`poolLogic`/`riskReminder` 生成文本经 `sanitize_research_text` 处理，禁止词：
- 买入 / 推荐买入 / 强烈推荐 / 今日买入 / 正式信号
- 目标价 / 止损价 / 建议仓位

`compliance.py` 中 `COMPLIANCE_REPLACEMENTS` 会自动替换：
- "买入" → "高关注"
- "强烈推荐" → "高优先级研究样本"
- "目标价" → "模型观察价"
- "止损价" → "风险警戒价"
- "建议仓位" → "研究仓位"

## 18. 页面 READY / NOT_READY 展示规则（2026-07-04 新增）

### 18.1 页面主接口

页面 `/pools`（`frontend/src/app/pools/page.tsx`）唯一数据来源是 `GET /api/strategy-pools`，**不使用任何前端预设股票**。`SCHEME_LABELS` 仅是方案 ID → 中文名映射，不含 symbol/name。

### 18.2 READY 方案展示

`scheme.status === "READY" && items.length > 0` → 渲染真实股票卡片网格。每只股票显示：name / symbol / 观察分 / rating / poolLogic（空显示「入池逻辑待生成」）/ riskReminder（空显示「风险提醒待生成」）/ industry / sector / concepts（空显示「概念板块：待接入」）/ sourceStatus / detailUrl→`/stocks/{symbol}`。

### 18.3 NOT_READY 方案展示

`scheme.status === "NOT_READY"` → 渲染「数据缺口说明卡」（不是错误提示）：
- 当前状态：数据不足
- notReadyReason → 产品解释文案映射：
  - `dividend_yield_no_history`：「当前数据库尚无有效股息率数据，低估值高分红策略暂不能生成。需补充 daily_basic 的 dv_ratio / dv_ttm 或 dividend_yield 字段。」
  - `turnover_rate_no_history`：「当前数据库尚无有效换手率数据，券商弹性策略暂不能生成。需补充 daily_basic 的 turnover_rate 字段。」
  - `market_cap_no_history`：「当前数据库尚无有效市值数据，相关策略暂不能生成。」
  - `valuation_no_history`：「当前估值字段覆盖不足，相关策略暂不能生成。」
  - `unknown`：「该方案暂不具备真实筛选条件。」
- missingFields → 人类可读文案：turnover_rate→换手率数据缺失 / dividend_yield→股息率数据缺失 / dv_ratio→分红率数据缺失 / market_cap→市值数据缺失 / concepts→概念标签待接入 / poolLogic→入池逻辑待生成 / riskReminder→风险提醒待生成 / pe→估值 PE 数据覆盖不足 / pb→估值 PB 数据覆盖不足 / roe→ROE 数据覆盖不足
- items=0 显示「该方案暂无真实入池标的」，**不填样例股票**

### 18.4 为什么方案2/3 不应强行 READY

- 方案2（`dividend_core_asset`）：DB 全库 `dividend_yield>0` 记录为 0，`notReadyReason=dividend_yield_no_history`。在补全 daily_basic.dv_ratio/dv_ttm 前，强行 READY 会展示无依据股票，违反「不补假数据」契约。
- 方案3（`broker_elasticity`）：DB 中 229859 条 `turnover_rate` 全为 0.0，`notReadyReason=turnover_rate_no_history`。0 值等同缺失（方案3 过滤 0 值），强行 READY 会用 0 换手率筛选券商弹性，逻辑不成立。
- NOT_READY 是数据缺口声明，不是功能故障；页面诚实展示缺口，引导数据补全而非编造标的。

### 18.5 Tushare proxy 当前不可用，不继续 live 回填

- `https://tu.brze.top/api/pro` 返回 HTTP 404 `{"detail":"Not Found"}`，proxy daily_basic 不可用。
- official daily_basic free tier 1次/分钟，全库 23 万行补全不可行。
- 历史写入根因已修：`real_pipeline.py` / `eastmoney_provider.py` / `yahoo_provider.py` 缺失值不再写 0，改为 None。但 DB 现存 0 值不回填、不删除，策略层用 `<=0 视为缺失` 兜底。
- 结论：不继续 live 回填，不 apply，等 token 升级或换数据源。

### 18.6 sourceStatus 展示规则

三层（顶层 / scheme / item）都展示 sourceStatus 徽章：来源 / 范围 / 更新时间 / 缺失字段。
- `source` 取值：real_calculated / database / cache / stale_cache / public_live / unavailable
- `scope` 取值：strategy_pool / candidate_pool / single_stock / risk_observation / unavailable
- **`candidate_pool` 不得作为 `source`**。若发现 `source=candidate_pool` 或 `scope=candidate_pool`，页面显示异常徽章「source/scope 口径待修复」，但不崩溃。

### 18.7 状态处理

| 状态 | 文案 |
|---|---|
| Loading | 加载策略股票池...（SkeletonTable） |
| Error | 策略股票池数据暂不可用，请稍后重试。 |
| Partial（meta.dataMode=partial） | 黄色提示：当前策略池为部分可用状态，部分方案因关键字段缺失暂未生成。 |
| Empty（schemes=0） | 策略股票池暂无方案数据 |
| Scheme NOT_READY | 该方案暂不具备真实筛选条件（数据缺口说明卡） |
| RiskItems Empty | 风险观察池暂未生成 |
| AllItems Empty | 全部策略股票列表暂无标的 |

### 18.8 不构成投资建议

页面底部保留 disclaimer：「本页面仅供研究观察，不构成投资建议。」渲染层禁止出现：买入推荐 / 今日买入 / 强烈推荐 / 必买 / 正式信号 / 确定性机会 / 全市场精选 / 稳赚。
