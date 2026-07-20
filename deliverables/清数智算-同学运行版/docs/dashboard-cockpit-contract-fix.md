# Dashboard Cockpit 数据契约修复（本轮）

> 适用：`/api/dashboard/cockpit`，修复 /dashboard 首页「今日重点信号观察」「策略观察池」两个模块的数据可信问题。

## 1. 本轮修复的问题

1. `risk_observation_samples[].sourceStatus.source = "candidate_pool"` —— source/scope 混用
2. `priorityFocus[].sourceStatus` 曾为 null（上轮已修，本轮确认）
3. reason/risk 依赖前端映射表，无后端结构化字段
4. `updatedAt` 全 null，无法判断数据新旧
5. concepts 无 DB 列，需诚实收口

## 2. source / scope 新口径

- **source** 表示数据来源类型：`real_calculated` / `database` / `public_live` / `cache` / `stale_cache` / `quick_seed_demo` / `unavailable`
- **scope** 表示数据范围：`candidate_pool` / `watchlist` / `single_stock` / `sector` / `concept` / `demo_sample` / `unavailable`
- **candidate_pool 永远放 scope，不放 source**

| 数据情形 | source | scope | message |
|---|---|---|---|
| priorityFocus（StockScore 计算） | `real_calculated` | `candidate_pool` | 基于已接入评分与候选池计算生成 |
| risk_observation_samples（TradeSignal 风险观察） | `real_calculated` | `candidate_pool` | 基于已接入信号与风险观察样本生成 |
| demo 数据 | `quick_seed_demo` | `demo_sample` | 演示样本，仅用于展示结构 |
| 不可用 | `unavailable` | `unavailable` | 数据暂不可用 |

## 3. priorityFocus 数据结构（本轮补字段）

```
{
  symbol, name, market, score, rating, signal_label,
  primary_reason, detail_url, source(旧兼容),
  industry: string|null, sector: string|null, concepts: string[],
  observationReason: string|null,   ← 本轮新增（StockScore.reason_summary 拆分）
  riskReminder: string|null,        ← 本轮新增
  reasonSource: "stock_score_reason_summary"|"fallback_empty",
  sourceStatus: { source, provider, scope, updatedAt, message, missingFields, ... }
}
```

## 4. risk_observation_samples 数据结构（本轮补字段）

同 priorityFocus，`observationReason`/`riskReminder` 来源相同，`updatedAt` 优先 `TradeSignal.signal_date`。

## 5. observationReason / riskReminder 来源

后端 `build_observation_explanation(stock_score, trade_signal)`：
- 优先 `StockScore.reason_summary`（已存在且填充）
- 结构 `优势: xxx | 风险: xxx`，按 `|` 拆分：左→observationReason，右→riskReminder
- 无法拆分时全文放 observationReason，riskReminder=null
- 无 reason_summary → null + missingFields
- **不调用 AI，不编造风险，不生成投资建议**

## 6. reasonSource 说明

| reasonSource | 含义 |
|---|---|
| `stock_score_reason_summary` | 来自 StockScore.reason_summary 拆分 |
| `trade_signal` | 来自 TradeSignal（当前模型无此字段，预留） |
| `fallback_empty` | 后端无可用字段，前端用 fallback 文案 |

前端 `reasonSourceHint`：`fallback_empty`→显示"系统观察口径"弱提示，不误导为真实模型解释。

## 7. updatedAt 来源和限制

| 模块 | updatedAt 来源 | 说明 |
|---|---|---|
| priorityFocus | `meta.signal_date`（=max(DailyPrice.trade_date)） | 评分批次日期，非实时 |
| risk_observation_samples | `TradeSignal.signal_date`，回退 `meta.signal_date` | 信号批次日期 |

- **不用 date.today() 冒充**
- **不用系统当前时间当数据更新时间**
- null 时 missingFields 含 `updatedAt`，前端不显示更新时间

## 8. concepts 为什么仍 NOT_READY

- Stock 表无 concepts 列
- 后端始终返回 `concepts=[]` + `missingFields` 含 `concepts`
- 前端显示"概念板块：待接入"
- **不写死白酒/银行/券商/光伏/AI 等标签**

## 9. 前端 fallback 文案边界

`SIGNAL_COPY_MAP` / `STRATEGY_COPY_MAP`：
- ✅ 仅提供 `fallbackReason`/`fallbackRisk`/`fallbackScore` 兜底
- ✅ 优先级：后端 `observationReason` > `fallbackReason`；后端 `riskReminder` > `fallbackRisk`；后端 `score` > `fallbackScore`
- ✅ 绝不覆盖后端真实字段
- ✅ 非数据源、非模型结果
- 当前映射 < 10 只，暂保留组件内

## 10. 剩余风险和下一步

- `reason_summary` 含历史编码脏数据（GBK→UTF-8 误存），前端 `sanitizeDisplayText` 修复展示
- `concepts` 待后端接入概念数据源
- `TradeSignal` 缺 `reason`/`risk_reminder` 列，待 schema 迁移
