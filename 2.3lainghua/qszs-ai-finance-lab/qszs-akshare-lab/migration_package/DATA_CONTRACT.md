# 核心池数据合同

> 基于 qszs-akshare-lab 已验证字段。单位标注 INFERRED 表示基于源码交叉验证推断，未经官方文档确认。

## 字段合同

| 字段 | 类型 | 单位 | 来源 | 必填 | 缺失规则 | 前端展示 | 报告生成 |
|---|---|---|---|---|---|---|---|
| code | TEXT | — | normalizer | ✅ | 不可为空 | 代码 | 代码 |
| market | TEXT(A/HK) | — | router | ✅ | 不可为空 | 市场标签 | 市场标签 |
| name | TEXT | — | provider | ✗ | "—" | 名称 | 名称 |
| price | REAL | CNY/HKD | tencent/sina | ✅ | 快照降级为NOT_READY | "暂无行情" | "快照不可用" |
| change_pct | REAL | % | tencent/sina | ✗ | "—" | "—" | "—" |
| volume | REAL | shares | tencent/sina | ✗ | "—" | "—" | "—" |
| amount | REAL | CNY/HKD | tencent/sina | ✗ | "—" | "—" | "—" |
| pe_ratio | REAL | 倍数 | tencent | ✗ | "PE暂无" | "PE暂无" | 跳过PE分析 |
| pb_ratio | REAL | 倍数 | tencent | ✗ | A股: "PB暂无", **港股: "PB暂无，当前数据源不支持"** | 同上 | 港股自动跳过PB |
| total_market_cap | REAL | CNY/HKD | tencent | ✗ | "市值暂无" | "市值暂无" | 跳过市值分析 |
| float_market_cap | REAL | CNY/HKD | tencent | ✗ | "—" | "—" | "—" |
| open | REAL | CNY/HKD | tencent | ✅(kline) | K线降级为NOT_READY | K线图 | K线表 |
| high | REAL | CNY/HKD | tencent | ✅(kline) | — | — | — |
| low | REAL | CNY/HKD | tencent | ✅(kline) | — | — | — |
| close | REAL | CNY/HKD | tencent | ✅(kline) | — | — | — |
| trade_date | TEXT | YYYY-MM-DD | tencent | ✅(kline) | — | K线日期 | K线日期 |
| kline_rows | INTEGER | 条 | storage | ✗ | "K线数据不足" | readiness badge | PARTIAL标注 |
| provider_used | TEXT | — | router | ✅ | — | 数据源标注 | 数据来源行 |
| fallback_level | INTEGER | 0/1/99 | router | ✅ | — | — | — |
| confidence_level | TEXT | HIGH/MEDIUM/LOW | router | ✅ | — | badge颜色 | badge颜色 |
| readiness_level | TEXT | L1/L2/L2_PB_MISSING/NOT_READY | auditor | ✅ | — | 核心badge | 报告header |
| missing_fields | JSON | — | normalizer | ✗ | — | 缺失字段列表 | 缺失字段清单 |
| fetched_at | TEXT | ISO8601 | storage | ✅ | — | "更新于..." | "数据采集时间" |

## 港股 PB 缺失规则

- 当前港股 8/8 PB=NULL, missing_reason=NOT_SUPPORTED_BY_PROVIDER
- **不得填 0** — 必须保持 NULL
- **不得用 PE 代替 PB**
- 前端 PB 栏显示: "PB 暂无，当前数据源不支持"
- 报告中自动跳过 PB 相关分析
- readiness 降级为 L2_ANALYZABLE_WITH_PB_MISSING

## Code 格式规则

| 市场 | 标准格式 | 示例 |
|---|---|---|
| A股 | 6位纯数字 | 600519, 000001, 300750 |
| 港股 | 5位纯数字 | 00700, 09988, 01810 |

## 单位状态

**全部字段单位当前为 INFERRED** — 基于 daily_stock_analysis 源码交叉验证 + 实际数据合理性检查。

腾讯接口: 市值=`亿`×1e8→元, PE/PB=倍数, 涨跌幅=%。新浪接口: 价格=元, 成交量=股。

需多源对比验证后改为 CONFIRMED。

## 不能生成的结论

- 任何买入/卖出/持有建议
- 目标价预测
- 仓位建议
- 财务分析结论 (ROE/EPS/毛利率等未入库)
- 港股 PB 分析
- AI 生成的投资观点
