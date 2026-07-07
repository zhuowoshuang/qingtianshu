# 全股票池数据质量审计报告
> 生成时间: 2026-07-07 11:34
> 审计范围: 21 只股票

## 总览: READY=0 | PARTIAL=21 | NOT_READY=0

## 逐只股票详情

| 代码 | 市场 | 快照 | K线 | 综合 | K线条数 | 延迟(分) | 滞后(交易日) | 缺失字段 | 异常 |
|------|------|------|-----|------|---------|----------|-------------|----------|------|
| 600519 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount |  |
| 000858 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount |  |
| 000333 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount |  |
| 600036 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount |  |
| 601318 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount |  |
| 300059 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount |  |
| 300750 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount |  |
| 002594 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount |  |
| 601012 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount | pe_ratio<0(公司亏损) |
| 601899 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount |  |
| 002415 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount |  |
| 600276 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount |  |
| 600900 | A | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | 3 | 0 | snapshot.amount |  |
| 00700 | HK | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | None | 0 | snapshot.pb_ratio, snapshot.turnover_rate |  |
| 09988 | HK | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | None | 0 | snapshot.pb_ratio, snapshot.turnover_rate |  |
| 03690 | HK | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | None | 0 | snapshot.pb_ratio, snapshot.turnover_rate | pe_ratio<0(公司亏损) |
| 01810 | HK | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | None | 0 | snapshot.pb_ratio, snapshot.turnover_rate |  |
| 00941 | HK | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | None | 0 | snapshot.pb_ratio, snapshot.turnover_rate |  |
| 00883 | HK | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | None | 0 | snapshot.pb_ratio, snapshot.turnover_rate |  |
| 02318 | HK | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | None | 0 | snapshot.pb_ratio, snapshot.turnover_rate |  |
| 01299 | HK | ⚠️ PARTIAL | ✅ READY | ⚠️ PARTIAL | — | None | 0 | snapshot.pb_ratio, snapshot.turnover_rate |  |

## 上线候选判断

### ✅ 可用于上线候选 (0 只)
- 无

### ⚠️ 仅作补充参考 (21 只)
- 600519 (A)
- 000858 (A)
- 000333 (A)
- 600036 (A)
- 601318 (A)
- 300059 (A)
- 300750 (A)
- 002594 (A)
- 601012 (A)
- 601899 (A)
- 002415 (A)
- 600276 (A)
- 600900 (A)
- 00700 (HK)
- 09988 (HK)
- 03690 (HK)
- 01810 (HK)
- 00941 (HK)
- 00883 (HK)
- 02318 (HK)
- 01299 (HK)

### ❌ 当前不能信 (0 只)
- 无

## 剩余风险

- 财务指标未入库(第二轮)
- 港股数据来自东财接口，交易所直连数据待验证
- 涨跌停/停牌等边界情况未经充分测试
- 单位推断基于源码交叉验证，未经实际对比确认
