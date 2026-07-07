# 迁移前后验收 SQL

## 1. 核心池 readiness 分布

```sql
SELECT readiness_level, COUNT(*) AS cnt
FROM data_quality
WHERE code IN (core_pool_list)
GROUP BY readiness_level;
```
**预期**: L2_ANALYZABLE=13, L2_ANALYZABLE_WITH_PB_MISSING=8
**失败说明**: 核心池数据质量异常, 需重新审计

## 2. Kline code 空值

```sql
SELECT COUNT(*) FROM kline_daily WHERE code IS NULL OR code = '';
```
**预期**: 0
**失败说明**: K线数据完整性 BUG 未修复, 迁移阻塞

## 3. Kline 21只分组

```sql
SELECT code, market, COUNT(*) AS bars
FROM kline_daily
WHERE code IN (core_pool_list)
GROUP BY code, market
ORDER BY market, code;
```
**预期**: 21 rows, 每只 bars >= 60
**失败说明**: 部分核心池 K线缺失或不足

## 4. 港股 PB missing

```sql
SELECT code, pb_ratio, pb_ratio IS NULL AS is_null
FROM snapshots WHERE market = 'HK';
```
**预期**: 8 rows, 全部 is_null=true
**失败说明**: 港股 PB 被伪造或数据异常

## 5. L3_REPORTABLE 关停

```sql
SELECT COUNT(*) FROM data_quality WHERE readiness_level = 'L3_REPORTABLE';
```
**预期**: 0
**失败说明**: L3 被错误启用, 需立即关停

## 6. NOT_CHECKED 数量

```sql
SELECT readiness_level, COUNT(*) FROM data_quality
WHERE readiness_level = 'NOT_READY' OR readiness_level IS NULL
GROUP BY readiness_level;
```
**预期**: ~8292
**失败说明**: NOT_CHECKED 数量异常

## 7. Provider stats 健康

```sql
SELECT provider_name, market, data_type, success_count, failure_count
FROM provider_stats
ORDER BY data_type, market;
```
**预期**: >= 4 providers, success_count > 0, failure_count = 0 (或低)
**失败说明**: provider 链路异常

## 8. Coverage 双口径

```sql
SELECT market, data_type, field_name,
       universe_coverage_pct, checked_coverage_pct,
       checked_count, not_checked_count
FROM coverage_audit_summary
WHERE field_name IN ('price', 'pe_ratio', 'has_kline')
ORDER BY market, data_type, field_name;
```
**预期**: checked_coverage_pct > 0 (针对已检查股票), universe_coverage_pct < 1%
**失败说明**: 口径合并或计算错误

## 9. A股 universe code 格式

```sql
SELECT COUNT(*) FROM market_universe
WHERE market = 'A'
  AND (code LIKE 'sh%' OR code LIKE 'sz%' OR code LIKE 'bj%');
```
**预期**: 0
**失败说明**: universe code 格式未统一

## 10. 快照完整性

```sql
SELECT market, COUNT(*) FROM snapshots
WHERE code IN (core_pool_list)
GROUP BY market;
```
**预期**: A=13, HK=8
**失败说明**: 核心池快照缺失
