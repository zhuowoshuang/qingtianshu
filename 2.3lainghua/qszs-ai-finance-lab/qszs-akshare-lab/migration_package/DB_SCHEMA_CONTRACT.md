# DB Schema 迁移合同

## snapshots

| 列 | 类型 | PK | 不可为空 | 说明 |
|---|---|---|---|---|
| code | TEXT | ✅ | ✅ | A股6位/HK5位 |
| market | TEXT(A/HK) | ✅ | ✅ | |
| name | TEXT | | | |
| price | REAL | | | |
| change_pct | REAL | | | |
| volume | REAL | | | |
| amount | REAL | | | |
| pe_ratio | REAL | | | 港股可NULL |
| pb_ratio | REAL | | | **港股必NULL** |
| total_market_cap | REAL | | | |
| float_market_cap | REAL | | | |
| provider_used | TEXT | | ✅ | |
| fallback_level | INTEGER | | | 0/1/99 |
| field_confidence | TEXT | | | HIGH/MEDIUM/LOW |
| is_realtime_snapshot | INTEGER | | | 0/1 |
| is_kline_fallback | INTEGER | | | 0/1 |
| missing_fields | TEXT(JSON) | | | |
| unit_status | TEXT | | | INFERRED |
| fetched_at | TEXT | | ✅ | ISO8601 |

**唯一键**: `PRIMARY KEY (market, code)`
**PostgreSQL**: `market VARCHAR(2) CHECK(market IN('A','HK'))`, `code VARCHAR(6)`

## kline_daily

| 列 | 类型 | PK | 不可为空 | 说明 |
|---|---|---|---|---|
| code | TEXT | ✅ | ✅ | **校验: 不可为空** |
| market | TEXT | ✅ | ✅ | |
| trade_date | TEXT | ✅ | ✅ | YYYY-MM-DD |
| open | REAL | | ✅ | |
| high | REAL | | ✅ | |
| low | REAL | | ✅ | |
| close | REAL | | ✅ | |
| volume | REAL | | ✅ | |
| amount | REAL | | | |
| pct_chg | REAL | | | |
| adjust | TEXT | ✅ | ✅ | qfq/hfq |
| provider_used | TEXT | | | |
| fallback_level | INTEGER | | | |
| fetched_at | TEXT | | ✅ | |

**唯一键**: `PRIMARY KEY (market, code, trade_date, adjust)`
**关键约束**: `CHECK(code IS NOT NULL AND code != '')` — **防数据破坏**

## data_quality

| 列 | 类型 | PK | 说明 |
|---|---|---|---|
| code | TEXT | ✅ | |
| market | TEXT | ✅ | |
| readiness_level | TEXT | | L1/L2/L2_PB_MISSING/NOT_READY |
| snapshot_status | TEXT | | READY/PARTIAL/NOT_READY |
| kline_status | TEXT | | READY/PARTIAL/NOT_READY |
| missing_fields | TEXT(JSON) | | |
| conclusion | TEXT | | |
| updated_at | TEXT | | |

**唯一键**: `PRIMARY KEY (code, market)`

## provider_stats

| 列 | 类型 | PK | 说明 |
|---|---|---|---|
| provider_name | TEXT | ✅ | |
| market | TEXT | ✅ | |
| data_type | TEXT | ✅ | |
| success_count | INTEGER | | |
| failure_count | INTEGER | | |
| avg_latency_ms | REAL | | |
| consecutive_failures | INTEGER | | |
| last_error | TEXT | | |

**唯一键**: `PRIMARY KEY (provider_name, market, data_type)`

## market_universe

| 列 | 类型 | PK | 说明 |
|---|---|---|---|
| market | TEXT | ✅ | |
| code | TEXT | ✅ | A股6位纯数字, HK5位 |
| raw_code | TEXT | | 原始代码(带前缀) |
| name | TEXT | | |
| exchange | TEXT | | SH/SZ/BJ/HKEX |

**唯一键**: `PRIMARY KEY (market, code)`
**PostgreSQL 索引**: `CREATE INDEX ON market_universe(code) WHERE market='A'`

## coverage_audit_summary

| 列 | 说明 |
|---|---|
| universe_coverage_pct | 全市场口径 (available/total) |
| checked_coverage_pct | 已检查口径 (available/checked) |
| checked_count | 实际检查过的股票数 |
| not_checked_count | 未检查的股票数 |

## SQLite → PostgreSQL 适配要点

1. `CHECK(market IN('A','HK'))` → PostgreSQL 原生支持
2. `datetime('now')` → `NOW()` 或 `CURRENT_TIMESTAMP`
3. `INTEGER PRIMARY KEY` → `SERIAL` 或 `BIGSERIAL`
4. `INSERT ... ON CONFLICT DO UPDATE` → PostgreSQL 同样语法
5. WAL 模式不需要手动开启 (PostgreSQL 默认)
