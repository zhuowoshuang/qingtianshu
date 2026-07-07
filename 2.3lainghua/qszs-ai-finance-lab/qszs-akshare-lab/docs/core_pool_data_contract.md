# 清数智算核心池数据迁移合同

> 版本: 0.2.0 | 日期: 2026-07-07
> 范围: 13 A股 + 8 港股核心池

## 1. 适用范围

- **13 A股**: 600519,000858,000333,600036,601318,300059,300750,002594,601012,601899,002415,600276,600900
- **8 港股**: 00700,09988,03690,01810,00941,00883,02318,01299
- **覆盖**: snapshot / kline / valuation (PE/PB/市值)
- **不覆盖**: 财务(ROE/EPS)/新闻/公告/研报/AI报告

## 2. 字段合同

| 字段 | 类型 | 单位 | Provider | 必填 | 缺失展示 | 报告降级 |
|---|---|---|---|---|---|---|
| price | REAL | CNY/HKD | tencent/sina | ✅ | "暂无" | NOT_READY |
| change_pct | REAL | % | tencent/sina | ✅ | "—" | — |
| volume | REAL | shares | tencent/sina | ✗ | "—" | — |
| amount | REAL | CNY/HKD | tencent/sina | ✗ | "—" | — |
| pe_ratio | REAL | multiple | tencent | ✗ (HK✅) | "PE暂无" | L2→L1 |
| pb_ratio | REAL | multiple | tencent | ✗ (HK❌) | "PB暂无，当前数据源不支持" | L2→L2_PB_MISSING(HK) |
| total_market_cap | REAL | CNY/HKD | tencent | ✗ | "市值暂无" | L2→L1 |
| float_market_cap | REAL | CNY/HKD | tencent | ✗ | "—" | — |
| open | REAL | CNY/HKD | tencent | ✅ | "—" | KLINE→NOT_READY |
| high | REAL | CNY/HKD | tencent | ✅ | "—" | — |
| low | REAL | CNY/HKD | tencent | ✅ | "—" | — |
| close | REAL | CNY/HKD | tencent | ✅ | "—" | — |
| trade_date | TEXT | YYYY-MM-DD | tencent | ✅ | "—" | — |
| kline_rows | INTEGER | count | — | ✗ | "0" | PARTIAL |
| provider_used | TEXT | — | router | ✅ | "—" | — |
| fetched_at | TEXT | ISO8601 | — | ✅ | "—" | — |
| confidence_level | TEXT | HIGH/MEDIUM/LOW | router | ✅ | "—" | — |
| readiness_level | TEXT | L1/L2/... | auditor | ✅ | NOT_READY | — |

## 3. Readiness 规则

| Level | 条件 | 当前覆盖 |
|---|---|---|
| L1_BROWSABLE | price 有, snapshot/kline 至少其一 | 21/21 ✅ |
| L2_ANALYZABLE | L1 + kline>=60 + valuation>=2字段 | 13/13 A股 ✅ |
| L2_ANALYZABLE_WITH_PB_MISSING | 港股特化: L1+kline>=60+PE+市值, PB缺失 | 8/8 港股 ✅ |
| L3_REPORTABLE | L2 + 财务/新闻可用 | **当前关闭 (0/21)** |
| NOT_READY | L1不满足 | 0/21 ✅ |

## 4. 港股 PB 处理规则

- 当前港股 PB **不可稳定获得** (Tencent HK field[46] 返回英文简称)
- **不得填 0** — 必须保持 NULL
- **不得用 PE 代替 PB**
- **不得在前端/报告生成 PB 分析**
- 前端显示: "PB 暂无，当前数据源不支持"
- 报告中自动跳过 PB 相关判断
- readiness 降级为 L2_ANALYZABLE_WITH_PB_MISSING

## 5. 主项目迁移建议

### 可迁移

- `market_snapshot_router` — 多源快照路由
- `kline_router` — K线多源路由
- `normalizer` — 字段标准化(含单位推断 INFERRED)
- `storage schema` — 表结构(需改 PostgreSQL DDL)
- `provider_stats` — provider 稳定性统计
- `report_builder` — 数据摘要部分(不含AI分析)

### 暂不迁移

- 财务指标 / 新闻 / 公告 / 研报
- AI report (L3_REPORTABLE)
- 全市场覆盖声明
- 港股 PB

## 6. 验收 SQL

```sql
-- 核心池 snapshot 存在
SELECT COUNT(*) FROM snapshots WHERE code IN (core_list) → 21

-- K线完整
SELECT code, COUNT(*) FROM kline_daily WHERE code IN (core_list) GROUP BY code → 21 rows, all >=60

-- readiness 分布
SELECT readiness_level, COUNT(*) FROM data_quality WHERE code IN (core_list) GROUP BY readiness_level
-- EXPECTED: L2_ANALYZABLE=13, L2_ANALYZABLE_WITH_PB_MISSING=8

-- K线 code 不为空
SELECT COUNT(*) FROM kline_daily WHERE code IS NULL OR code='' → 0

-- 港股 PB 未伪造
SELECT COUNT(*) FROM snapshots WHERE market='HK' AND pb_ratio IS NOT NULL → 0
```

## 7. 风险

| 风险 | 等级 | 缓解 |
|---|---|---|
| 免费源稳定性 | 🟡 | tencent/sina 双源, provider_stats 监控 |
| 字段单位 INFERRED | 🟡 | 多源对比验证后再改 CONFIRMED |
| 港股 PB 缺失 | 🟡 | 标记 L2_WITH_PB_MISSING, 产品层提示 |
| 全市场 NOT_CHECKED | 🟡 | 不宣称全量覆盖 |
| PostgreSQL 适配 | 🟢 | schema 兼容,仅需改 DDL 语法 |
