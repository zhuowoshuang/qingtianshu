# Dashboard 信号模块数据契约

> 适用范围：`/dashboard` 首页「今日重点信号观察」「策略观察池 / 今日优先关注」两个模块。
> 本文档定义这两个模块的数据结构、来源、字段优先级与合规边界，供后续真实化接入对齐。

## 1. 今日重点信号观察 — 数据结构

**前端组件**：`frontend/src/components/dashboard/TodaySignalsPanel.tsx`
**数据接口**：`GET /api/dashboard/cockpit` → `sampleObservation.risk_observation_samples`（前 4 条）
**后端生成**：`backend/app/services/dashboard_cockpit.py::compute_sample_observation`

每条 item 字段：

| 字段 | 类型 | 来源 | 说明 |
|---|---|---|---|
| `symbol` | string | DB TradeSignal + Stock | 股票代码 |
| `name` | string | DB Stock | 股票名称 |
| `score` | number \| null | DB StockScore.total_score | **后端真实评分**，前端不覆盖 |
| `signal_label` | string | 后端 `_signal_label` | 中文信号标签 |
| `industry` | string \| null | DB Stock.industry | 真实行业，无则 null |
| `sector` | string \| null | DB Stock.sector | 真实板块，无则 null |
| `concepts` | string[] | 暂无 DB 列 | 始终 `[]`，待接入 |
| `sourceStatus` | ItemSourceStatus | 后端 `_build_source_status` | 统一来源状态对象 |

## 2. 策略观察池 / 今日优先关注 — 数据结构

**前端组件**：`frontend/src/components/dashboard/PriorityStocksPanel.tsx`
**数据接口**：`GET /api/dashboard/cockpit` → `priorityFocus`（前 3 条）
**后端生成**：`backend/app/services/dashboard_cockpit.py::compute_priority_focus`

每条 item 字段：

| 字段 | 类型 | 来源 | 说明 |
|---|---|---|---|
| `symbol` | string | DB Stock | 股票代码 |
| `name` | string | DB Stock | 股票名称 |
| `score` | number | DB StockScore.total_score | **后端真实评分**，前端不覆盖 |
| `rating` | string | DB StockScore.rating | 评级 |
| `signal_label` | string | 后端 `_signal_label` | 中文信号标签 |
| `primary_reason` | string | DB StockScore.reason_summary[:60] | 入池理由（截断） |
| `detail_url` | string | 后端拼接 | `/stocks/{symbol}` |
| `source` | string | 后端 | `"real_calculated"`（旧字段，兼容保留） |
| `industry` | string \| null | DB Stock.industry | 真实行业，无则 null |
| `sector` | string \| null | DB Stock.sector | 真实板块，无则 null |
| `concepts` | string[] | 暂无 DB 列 | 始终 `[]`，待接入 |
| `sourceStatus` | ItemSourceStatus | 后端 `_build_source_status` | 统一来源状态对象 |

## 3. sourceStatus 字段说明

```ts
interface ItemSourceStatus {
  source: "candidate_pool" | "database" | "public_live" | "cache" | "stale_cache" | "real_calculated" | "unavailable";
  provider: "database" | "baostock" | "akshare" | "tushare" | "local_cache" | "model" | "none";
  scope: "candidate_pool" | "watchlist" | "single_stock" | "demo_sample" | "unavailable";
  isRealtime: boolean;
  isCached: boolean;
  isStale: boolean;
  updatedAt: string | null;
  message: string;
  missingFields: string[];
}
```

后端构造规则（`_build_source_status`）：

| 数据情形 | source | provider | scope | message |
|---|---|---|---|---|
| 候选池观察样本（risk_samples） | `candidate_pool` | `database` | `candidate_pool` | 当前为候选池观察结果，非全市场信号 |
| 模型计算评分（priorityFocus） | `real_calculated` | `model` | `candidate_pool` | 基于已接入评分与候选池计算生成 |
| 数据不可用 | `unavailable` | `none` | `unavailable` | 数据暂不可用 |
| 缓存 | `cache` / `stale_cache` | `local_cache` | — | 缓存数据 |

前端徽标展示（`sourceBadge`）：

| source | 徽标文案 | 样式 |
|---|---|---|
| `candidate_pool` | 候选池 / 非全市场 | bg-slate-100 text-slate-600 |
| `unavailable` | 数据暂不可用 | bg-red-50 text-red-600 |
| `cache` / `stale_cache` | 缓存数据 | bg-blue-50 text-blue-600 |
| `real_calculated` / `database` | 模型计算 / 数据库 | bg-purple-50 text-purple-600 |
| 缺失 sourceStatus | 来源待确认 | bg-slate-50 text-slate-400 |

## 4. industry / concepts 字段说明

- `industry`：来自 DB `Stock.industry`（真实列），无数据返回 `null`，前端显示"待接入"
- `sector`：来自 DB `Stock.sector`（真实列），无数据返回 `null`
- `concepts`：**Stock 表无 concepts 列**，始终返回 `[]`，`missingFields` 含 `["concepts"]`

**禁止行为**：
- 不根据股票名称硬推行业
- 不写死白酒/银行/券商/光伏/AI/芯片等标签
- 不为好看补假概念

前端展示逻辑：
```
industry ?? null → 真实值 或 "待接入"
concepts.length > 0 → 真实标签 或 "待接入"
```

## 5. 观察分来源优先级

```
displayScore = backendScore  // 优先（DB StockScore.total_score）
            ?? fallbackScore // 仅后端缺失时用（映射表）
            ?? null          // 都没有则 null
```

- 后端 `score` 永远优先，前端映射表 `fallbackScore` **绝不覆盖**真实分数
- `null` 时显示"待生成"，**不显示 0**
- 页面文案统一叫"观察分"，不叫"正式评分"
- 映射表字段名已从 `score` 改为 `fallbackScore`，语义明确

## 6. 文案映射表边界

`SIGNAL_COPY_MAP`（TodaySignalsPanel）/ `STRATEGY_COPY_MAP`（PriorityStocksPanel）：

- ✅ 仅提供展示文案 fallback（信号理由、风险提醒、标签、fallbackScore）
- ✅ 非数据源、非模型结果
- ✅ 不能覆盖后端真实 score / industry / concepts / sourceStatus
- ✅ 未命中映射的 symbol 用通用安全文案
- ✅ 当前映射 < 10 只，暂保留在组件内；超过 10 只抽到独立 JSON 配置

## 7. 真实数据字段 vs fallback 展示文案

| 字段 | 真实数据 | fallback 展示文案 |
|---|---|---|
| symbol / name | ✅ 后端 DB | — |
| score（观察分） | ✅ 后端 StockScore | 映射表 fallbackScore（仅缺失时） |
| industry / sector | ✅ 后端 Stock 表 | "待接入"（无数据时） |
| concepts | ❌ 无 DB 列 | "待接入" |
| sourceStatus | ✅ 后端构造 | "来源待确认"（缺失时） |
| 信号理由 / 风险提醒 | ❌ 后端无专用字段 | 映射表文案 / 安全兜底 |
| signal_label | ✅ 后端 `_signal_label` | 映射表 label（覆盖为参考图中性标签） |

## 8. 不构成投资建议说明

- 标题与说明文案明确："当前为观察信号，不代表正式买入建议"、"非正式策略买入结果"
- 标签仅用中性研究词：信号观察 / 风险回落 / 低位观察 / 回踩观察
- 禁止词：BUY / ADD / WATCH / 买入推荐 / 正式信号 / 确定性机会 / 目标价 / 止损
- 每张卡含"风险提醒"框
- 观察分不叫"正式评分"

## 9. 后续需要后端补的数据

| 待补字段 | 优先级 | 说明 |
|---|---|---|
| `concepts` | 中 | 需新增概念数据源（Stock 表无 concepts 列） |
| `sourceStatus.updatedAt` | 低 | 当前固定 null，待缓存层接入时间戳 |
| `sourceStatus` 的 `cache` / `stale_cache` 分支 | 低 | 当前数据直接来自 DB，未走缓存；缓存层接入后启用 |
| `unavailable` 分支数据 | 低 | 当前数据可用时不触发；需在数据源全不可用时返回 |
| 信号理由 / 风险提醒 专用字段 | 中 | 当前靠映射表文案，后续宜后端生成结构化 reason/risk |
