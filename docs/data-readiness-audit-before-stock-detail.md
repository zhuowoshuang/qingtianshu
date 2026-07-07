# 清数智算数据就绪度审计报告（个股分析页改版前）

**日期**：2026-07-02  
**目的**：确认数据是否足以支撑 K 线、均线、布林轨、MACD、KDJ、策略池等功能

---

## 1. 数据架构总览

| 层 | 文件 | 用途 |
|----|------|------|
| Provider Router | `backend/app/services/data_provider/provider_router.py` | 统一数据选择：Tushare → BaoStock → 缓存 |
| Public Provider | `backend/app/services/data_provider/public_provider.py` | AKShare + BaoStock 适配 |
| Tushare Provider | `backend/app/services/data_provider/tushare_provider.py` | Tushare 适配（需 token） |
| iFinD Provider | `backend/app/services/data_provider/ifind_provider.py` | 预留，未接入 |
| Cache | `backend/app/services/cache/stock_cache.py` | 本地 JSON 缓存 |
| Free Data Source | `backend/app/services/free_data_source.py` | 聚合层：watchlist/gainers/sectors/market-brief |
| API | `backend/app/api/free_stocks.py` | 6 个 REST 接口 |

## 2. /api/adata 与 /api/free-stocks 边界

| 项目 | /api/adata | /api/free-stocks |
|------|-----------|-----------------|
| 定位 | AData 外部数据源迁移包 | 本地数据聚合层 |
| 当前状态 | 可用但 NETWORK_WARN | 主线接口 |
| 搜索 | `/api/adata/stocks/search` | `/api/stocks/search` |
| 行情 | `/api/adata/stocks/{symbol}/quote` | `/api/free-stocks/stock/{code}` |
| K线 | `/api/adata/stocks/{symbol}/kline` | 内嵌于 stock detail |
| 财务 | `/api/adata/stocks/{symbol}/financials` | 内嵌于 stock detail |
| 板块 | 无 | `/api/free-stocks/market/sectors` |
| 首页 | 未使用 | ✅ dashboard/market-brief |
| 个股页 | 部分使用（AData 补充区） | ✅ stock/{code} |

**建议**：后续个股分析页统一使用 `/api/free-stocks/stock/{code}`，AData 作为第三方补充数据源。

---

## 3. K 线能力审计结果

| 股票 | K线条数 | 日期范围 | OHLC | MA5/20/60 | 布林轨 | MACD | KDJ | readiness |
|------|:---:|------|:---:|:---:|:---:|:---:|:---:|------|
| 600519 贵州茅台 | 115 | 2026-01-05~06-29 | ✅ | ✅/✅/✅ | ✅ | ✅ | ✅ | READY_PARTIAL |
| 300750 宁德时代 | 115 | 2026-01-05~06-29 | ✅ | ✅/✅/✅ | ✅ | ✅ | ✅ | READY_PARTIAL |
| 002415 海康威视 | 115 | 2025-12-31~06-26 | ✅ | ✅/✅/✅ | ✅ | ✅ | ✅ | READY_PARTIAL |
| 000858 五粮液 | 115 | 2025-12-31~06-26 | ✅ | ✅/✅/✅ | ✅ | ✅ | ✅ | READY_PARTIAL |
| 600036 招商银行 | 115 | 2026-01-05~06-29 | ✅ | ✅/✅/✅ | ✅ | ✅ | ✅ | READY_PARTIAL |

**结论**：
- 5 只股票均 115 bars，可做 MA5/MA20/MA60/Bollinger20/MACD/KDJ/RSI14 ✅
- 不足 120 条，MA120 和 1 年 K 线图暂不可做
- 不足 250 条，完整年化指标暂不可做
- **可以立刻做默认最近 3 个月 K 线 + MA + 布林轨 + MACD + KDJ**

---

## 4. 财务能力审计结果

| 股票 | 财务期数 | 最新报告期 | 关键字段完整度 | 可用于五维评分 | readiness |
|------|:---:|------|------|:---:|------|
| 600519 贵州茅台 | 8 | 2026Q1 | 9/10 (缺 gross_margin) | ✅ | FINANCIAL_READY |
| 300750 宁德时代 | 8 | 2026Q1 | 9/10 (缺 gross_margin) | ✅ | FINANCIAL_READY |
| 002415 海康威视 | 8 | 2026Q1 | 9/10 (缺 gross_margin) | ✅ | FINANCIAL_READY |
| 000858 五粮液 | 8 | 2026Q1 | 10/10 (完整) | ✅ | FINANCIAL_READY |
| 600036 招商银行 | 8 | 2026Q1 | 9/10 (缺 gross_margin) | ✅ | FINANCIAL_READY |

**结论**：
- 5 只股票均有 8 期财务数据 ✅
- 4/5 只缺 `gross_margin`（需重抓或本地计算）
- 其他关键字段（revenue/profit/roe/debt_ratio/eps）完整
- **可用于五维评分**

---

## 5. strategyPools 真实化条件

| 条件 | 当前状态 |
|------|:---:|
| 五维评分接口 | ✅ `score_all_stocks` 已实现 |
| 策略池表/缓存 | ❌ 无独立表 |
| 低估修复策略接口 | ❌ 无 |
| 趋势改善策略接口 | ❌ 无 |
| 风险回落策略接口 | ❌ 无 |
| strategyPools 数据结构 | ❌ market-brief 中为空数组 |

**建议接口结构**：
```json
{
  "strategyPools": [
    {
      "schemeId": "low_valuation_repair",
      "schemeName": "低估修复",
      "items": [{"symbol": "600519", "name": "贵州茅台", "score": 43.0, "sourceStatus": {...}}],
      "sourceStatus": {"source": "database", "scope": "single_stock"}
    }
  ]
}
```

---

## 6. market-brief 契约审计

| 后端字段 | 前端类型 | 一致性 | 说明 |
|---------|---------|:---:|------|
| `strategySummary.marketView` | ✅ | ✅ | |
| `marketOverview` | `any[]` | ✅ | 空数组安全 |
| `keySignals` | `any[]` | ✅ | 空数组安全 |
| `sectorSentiment.mainlineSectors` | `SectorRankItem[]` | ✅ | |
| `shortRankings.gainers5d` | `WeeklyTopGainerItem[]` | ✅ | |
| `strategyPools` | `any[]` | ✅ | 空数组安全 |
| `sourceStatus` | 每个子模块都有 | ✅ | |

**结论**：契约一致，无 nullable 风险。

---

## 7. 哪些功能可以立刻做

| 功能 | 数据就绪度 | 建议 |
|------|:---:|------|
| 3 个月 K 线图 | ✅ 115 bars | 立刻做 |
| MA5/MA20/MA60 均线 | ✅ | 立刻做 |
| 布林轨 20 日 | ✅ | 立刻做 |
| MACD 12/26/9 | ✅ | 立刻做 |
| KDJ 9 日 | ✅ | 立刻做 |
| 最高点/最低点标记 | ✅ | 立刻做 |
| 放大按钮 | ✅ 纯 UI | 立刻做 |
| 个股详情页 | ✅ /api/free-stocks/stock/{code} | 立刻做 |

## 8. 哪些只能做部分能力

| 功能 | 原因 | 建议 |
|------|------|------|
| 1 年 K 线图 | 仅 115 bars（不足 250） | 做空状态"数据不足 250 日，暂不支持完整年化" |
| MA120 | 不足 120 bars | 做空状态 |
| 策略股票池真实化 | 无独立策略接口 | 先用评分接口替代 |

## 9. 哪些不能做

| 功能 | 原因 |
|------|------|
| 全市场涨跌排行 | 无全市场扫描能力 |
| 行业情绪 | AKShare 板块不可达 |
| 正式重点信号 | 45 条真实评分全 SELL |
| iFinD 深度数据 | 未接入 |

---

## 10. 结论

**可以进入个股分析页改版**。K 线和财务数据已具备做 MA/布林轨/MACD/KDJ 的基础能力，5 只核心股票均有 115 条 OHLCV + 8 期财务数据。缺 gross_margin 字段可通过本地计算补充。
