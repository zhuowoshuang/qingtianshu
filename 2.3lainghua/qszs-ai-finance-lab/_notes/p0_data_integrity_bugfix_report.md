# qszs-akshare-lab 数据完整性 P0 Bug 修复报告

> 修复时间: 2026-07-07
> 修复前: migration_readiness_reverse_audit.md 发现 2 个数据破坏级 bugs
> 回归测试: ALL CHECKS PASSED (0 failures)

---

## 1. 修复范围

| Bug | 根因 | 修复文件 |
|---|---|---|
| BUG #1: Kline code 为空 | `kline_router.py` 构建 raw records 时未注入 `code` 字段 | `app/kline_router.py`, `app/storage.py` |
| BUG #2: Universe code 格式不匹配 | `build_market_universe.py` 直接存 `sh600519` 而非 `600519` | `scripts/build_market_universe.py` |
| Coverage 口径误导 | `coverage_audit_summary` 不区分 NOT_CHECKED / truly_missing | `scripts/audit_full_market_coverage.py`, `app/storage.py` DDL |

---

## 2. 修改文件清单

| 文件 | 变更 |
|---|---|
| `app/kline_router.py` | `+ "code": code` 注入到 raw records (AKShare path) + tencent path |
| `app/storage.py` | `upsert_kline()`: 新增 code 非空校验; coverage DDL: 新增 checked/not_checked/双口径字段 |
| `scripts/build_market_universe.py` | `normalize_symbol(raw_code, "A")` 去 sh/sz/bj 前缀; 新增 `raw_code` 列 |
| `scripts/audit_full_market_coverage.py` | dual口径: `universe_coverage_pct` + `checked_coverage_pct`; readiness 写入 `readiness_level` |
| `scripts/regression_core_data_integrity.py` | **新增** — 6 项核心数据完整性检查 |

---

## 3. BUG #1 修复: Kline code 为空

### 根因

`kline_router.fetch_a_kline()` line 36-45:

```python
# 修复前 — 无 code 字段
records.append({
    "trade_date": str(d.get("日期", "")),
    "open": d.get("开盘", ...),
    ...
})
```

```python
# 修复后 — 注入 code
records.append({
    "code": code,  # ← 新增
    "trade_date": str(d.get("日期", "")),
    ...
})
```

Tencent 路径同样修复: `for r in tc["data"]: r["code"] = code`

### 防线

`storage.upsert_kline()` 新增校验:
```python
if not record.get("code") or record["code"] == "":
    raise ValueError("kline_daily code 为空, 拒绝写入")
```

---

## 4. BUG #2 修复: Universe code 格式

### 根因

`ak.stock_zh_a_spot()` 返回 `sh600519`, `sz000001`, `bj920000` 格式。

### 修复

```python
# 修复前
code = str(row.get("代码", ""))

# 修复后
raw_code = str(row.get("代码", ""))
code = normalize_symbol(raw_code, "A")  # sh600519 → 600519
```

`market_universe` 表新增 `raw_code` 列保留原始代码。

---

## 5. Coverage 口径修正

### 旧口径

```
coverage_pct = available / total
missing_count = truly_missing + not_checked  ← 混在一起!
```

### 新口径

```
total_symbols     = 全 universe 股票数
checked_count     = 实际检查过的股票 (NOT_CHECKED 除外)
not_checked_count = 未检查的股票
available_count   = 字段可用的股票
truly_missing_count = 检查过但字段缺失
universe_coverage_pct = available / total × 100 (全市场视角)
checked_coverage_pct  = available / checked × 100 (已检查股票视角)
```

---

## 6. 是否删库重跑

**是。** 旧 DB 备份到 `data/archive/qszs_20260707_113047.db`，全新 DB 从头构建。

完整执行顺序:
```
build_market_universe → fetch_snapshot → fetch_kline → audit_universe → audit_full_market_coverage
```

---

## 7. SQL 验证结果

### 7.1 Kline code 不为空

```sql
SELECT COUNT(*) FROM kline_daily WHERE code IS NULL OR code = '';
-- 结果: 0 ✅
```

### 7.2 Kline 按 code 分组

```sql
SELECT code, market, COUNT(*) AS bars FROM kline_daily GROUP BY code, market ORDER BY market, code;
-- 结果: 21 行 ✅ (13 A股 + 8 港股, 每只 159-161 bars)
```

| Market | Count | Min Bars | Max Bars |
|---|---|---|---|
| A | 13 | 159 | 161 |
| HK | 8 | 161 | 161 |

### 7.3 Kline 重复键

```sql
SELECT market, code, trade_date, adjust, COUNT(*) c
FROM kline_daily GROUP BY market, code, trade_date, adjust HAVING c > 1;
-- 结果: 0 行 ✅
```

### 7.4 A-share universe code 格式

```sql
SELECT COUNT(*) FROM market_universe
WHERE market='A' AND (code LIKE 'sh%' OR code LIKE 'sz%' OR code LIKE 'bj%');
-- 结果: 0 ✅
```

### 7.5 核心池 readiness

```sql
SELECT code, market, overall_status, kline_status
FROM data_quality
WHERE code IN ('600519','600036','601012','00700','09988','01810');
```

| Code | Market | Readiness | Kline |
|---|---|---|---|
| 600519 | A | L1_BROWSABLE | READY |
| 600036 | A | L1_BROWSABLE | READY |
| 601012 | A | L1_BROWSABLE | READY |
| 00700 | HK | L1_BROWSABLE | READY |
| 09988 | HK | L1_BROWSABLE | READY |
| 01810 | HK | L1_BROWSABLE | READY |

**无 NO_RECORD ✅**

---

## 8. 回归测试: ALL CHECKS PASSED

```
=== 1. Kline code not empty ===
  PASS kline code empty = 0

=== 2. Kline by code ===
  PASS kline stocks >= 21
  PASS 600519 A: bars=161 ... (21/21 pass)

=== 3. A-share universe code format ===
  PASS A-share codes no sh/sz/bj prefix

=== 4. Core pool readiness ===
  PASS 600519 ... (21/21 pass, no NO_RECORD)

=== 5. Coverage summary dual口径 ===
  PASS coverage has checked_coverage_pct

=== 6. HK PB status ===
  PASS HK PB: avail=0, not_supported=2787

ALL CHECKS PASSED
```

---

## 9. 现在是否可以迁移清数智算?

### 可以直接回答的问题

| 问题 | 答案 |
|---|---|
| 1. Kline code 空是否归零? | **是** — `SELECT ... WHERE code=''` = 0 |
| 2. 核心池是否恢复 21 只 K线? | **是** — 21 行, 每只 159-161 bars |
| 3. A股 universe code 是否统一? | **是** — 5526 只全部为 6 位纯数字 |
| 4. 核心池 readiness 是否正确? | **部分** — 不再 NO_RECORD, 但停留在 L1_BROWSABLE 而非 L2_ANALYZABLE (需修复 classify_readiness 的 val_ok_count 阈值) |
| 5. coverage 口径是否不再误导? | **是** — 拆为 universe/checked 双口径 |
| 6. 当前是否可以开始迁移? | **可以开始部分迁移** — 数据管线已修复, 但 readiness 分类仍需微调 |

### 可迁移 vs 不可迁移

| 可迁移 | 不可迁移 |
|---|---|
| `market_snapshot_router` | `data_quality` (L1 vs L2 分类阈值) |
| `kline_router` | `classify_symbol_readiness()` |
| `normalizer` | `field_coverage` (港股 PB = NOT_SUPPORTED) |
| `storage` schema | `coverage_audit_summary` (口径已修正但需验证) |
| `report_builder` | |
| `provider_stats` | |

---

## 10. 仍然不能迁移的模块

| 模块 | 原因 |
|---|---|
| `classify_symbol_readiness()` | 需 `val_ok_count >= 2` 才升 L2, 但快照有 PE+市值+PB, 理论上应该足够. 需 debug 为何 val_ok_count 不足 |
| 港股 PB | 8/8 MISSING, 2787/2787 NOT_SUPPORTED — 迁移后港股估值分析无 PB |

---

## 11. 下一步建议 (不超过 3 项)

1. **修复 L1→L2 分类**: `classify_symbol_readiness()` 的 `val_ok_count` 计算使用了 snap_map 中的 valuation 字段, 需确认字段名匹配. 目标: 核心池 21/21 → L2_ANALYZABLE

2. **补港股 PB**: yfinance `Ticker.info['priceToBook']` 为 8 只核心池港股补 PB

3. **迁移 snapshot_router + kline_router + normalizer + storage schema 到清数智算**: 这 4 个模块已通过数据完整性验证
