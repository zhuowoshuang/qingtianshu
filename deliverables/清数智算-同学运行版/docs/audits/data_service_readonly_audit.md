# 清数智算数据服务只读审计报告

> 审计时间: 2026-07-06  
> 审计范围: daily_prices 表结构、数据质量、BaoStock 接入、provider_router、写入链路、NOT_READY 逻辑、AKShare 集成  
> 审计原则: 全程只读，不修改任何代码/数据/配置

---

## 1. 总结论

### 当前 turnover_rate 问题是数据源缺失、写入污染，还是两者都有？

**两者都有。**

- **写入污染**: `real_pipeline.py:478` 和 `seed.py:155,608` 两处将缺失的 turnover_rate 写成 `0` 而非 `None`。全库 229,859 条 `=0.0` 均来自一个 data inflow batch（2026-06 month）。
- **数据源缺失**: 即使修复写入逻辑，当前所有已接入数据源（Tushare 免费档限流、BaoStock 不请求 turn 字段、iFinD 不提供 turnover_rate、东方财富无此字段）均无法提供 turnover_rate > 0 的数据。

**结论**：两个问题必须同时解决——①修复 3 个写入点（写 0 → 写 NULL）②获取真实 turnover_rate 数据源。

### 当前 dividend_yield 问题是否真的阻塞主报告？

**是。** `strategy_pool.py` 第 500-501 行：全库 `dividend_yield > 0` 计数 = 0 → `dividend_yield_no_history` → 方案 2 永远 NOT_READY。这是确定性阻塞。

### BaoStock 是否已经请求 turn 字段？

**否。** `baostock_provider.py` 第 214-220 行 `query_history_k_data_plus` 请求字段为 `"date,open,high,low,close,volume,amount,pctChg,peTTM,pbMRQ"`，**不包含 `turn` 字段**。

### BaoStock 是否有机会补 turnover_rate？

**是，理论上可以。** BaoStock `query_history_k_data_plus` 支持 `turn` 字段（换手率），且 BaoStock 已成功接入项目。只需在请求字段中加入 `turn` 并映射到 `DailyPrice.turnover_rate`。

### AKShare 是否应该从"未集成不建议"改为"候选补充源"？

**应该。** AKShare 已安装（v1.18.64），已在 requirements.txt 中，已有 `eastmoney_provider` 中的港股 fallback 使用。其中 `stock_zh_a_hist` 不含换手率，但 `stock_individual_info_em`（东方财富个股信息）可能含换手率。可作为候选。

### 当前是否应该立即购买 Tushare 付费档？

**不应急于购买。** 应先尝试免费的 BaoStock `turn` 字段和 AKShare 候选接口。如果两个免费源均无法提供 turnover_rate，再评估 Tushare 付费档 ROI。

---

## 2. 数据库结构证据

### daily_prices 表结构（SQLAlchemy Model）

**文件**: `backend/app/models/daily_price.py`

```python
class DailyPrice(Base):
    __tablename__ = "daily_prices"

    id            = Column(Integer, primary_key=True, autoincrement=True)
    stock_id      = Column(Integer, ForeignKey("stocks.id"), nullable=False, index=True)
    trade_date    = Column(Date, nullable=False, index=True)
    open          = Column(Float)
    high          = Column(Float)
    low           = Column(Float)
    close         = Column(Float)
    pre_close     = Column(Float)
    volume        = Column(Float)
    turnover      = Column(Float, comment="成交额")      # 注意：成交额列名是 turnover，不是 amount
    turnover_rate = Column(Float, comment="换手率")
    market_cap    = Column(Float, comment="总市值")
    pe            = Column(Float, comment="市盈率")
    pb            = Column(Float, comment="市净率")
    dividend_yield = Column(Float, comment="股息率")
    created_at    = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("idx_stock_date", "stock_id", "trade_date", unique=True),
    )
```

### 关键字段说明

| 字段 | 类型 | NULL | 默认值 | 索引 | 唯一约束 |
|------|------|------|--------|------|---------|
| id | INTEGER | Not Null | auto | PK | - |
| stock_id | INTEGER | Not Null | - | ix_daily_prices_stock_id | - |
| trade_date | DATE | Not Null | - | ix_daily_prices_trade_date | - |
| open | FLOAT | Nullable | - | - | - |
| high | FLOAT | Nullable | - | - | - |
| low | FLOAT | Nullable | - | - | - |
| close | FLOAT | Nullable | - | - | - |
| pre_close | FLOAT | Nullable | - | - | - |
| volume | FLOAT | Nullable | - | - | - |
| turnover | FLOAT | Nullable | - | - | - |
| **turnover_rate** | **FLOAT** | **Nullable** | - | - | **(stock_id, trade_date)** UNIQUE |
| market_cap | FLOAT | Nullable | - | - | - |
| pe | FLOAT | Nullable | - | - | - |
| pb | FLOAT | Nullable | - | - | - |
| **dividend_yield** | **FLOAT** | **Nullable** | - | - | - |
| created_at | DATETIME | Nullable | CURRENT_TIMESTAMP | - | - |

**重要发现**:
- `daily_prices` 表**没有 `source` 列**，无法按数据源分组统计
- `daily_prices` 表**没有 `amount` 列**，成交额列名为 `turnover`
- `daily_prices` 表**没有 `updated_at` 列**

---

## 3. daily_prices 数据质量证据

### 基础统计

| 指标 | 数值 |
|------|------|
| 总记录数 | 231,154 |
| 覆盖股票数 | 2,017 |
| 最早 trade_date | 2025-12-01 |
| 最新 trade_date | 2026-07-02 |
| 每只股票平均日线 | 114.6 条 |

### 日线条数分布

| 条数范围 | 股票数 |
|---------|--------|
| >= 250 | 0 |
| 120-249 | 9 |
| 60-119 | 2,003 |
| 20-59 | 4 |
| < 20 | 1 |

### 关键字段缺失统计

```sql
SELECT
    SUM(CASE WHEN turnover_rate IS NULL THEN 1 ELSE 0 END) AS tr_null,
    SUM(CASE WHEN turnover_rate = 0 THEN 1 ELSE 0 END) AS tr_zero,
    SUM(CASE WHEN turnover_rate > 0 THEN 1 ELSE 0 END) AS tr_positive,
    SUM(CASE WHEN dividend_yield IS NULL THEN 1 ELSE 0 END) AS dy_null,
    SUM(CASE WHEN dividend_yield = 0 THEN 1 ELSE 0 END) AS dy_zero,
    SUM(CASE WHEN dividend_yield > 0 THEN 1 ELSE 0 END) AS dy_positive,
    SUM(CASE WHEN volume IS NULL THEN 1 ELSE 0 END) AS vol_null,
    SUM(CASE WHEN volume = 0 THEN 1 ELSE 0 END) AS vol_zero
FROM daily_prices;
```

| 字段 | NULL | = 0 | > 0 |
|------|------|-----|-----|
| **turnover_rate** | 1,295 | **229,859** | **0** |
| **dividend_yield** | **231,154** | 0 | **0** |
| volume | 0 | - | 231,154 |
| turnover (成交额) | 0 | - | 229,859 |

### 数据流入时间线

| 月份 | 记录数 | turnover_rate 状态 |
|------|--------|-------------------|
| 2026-06 | 229,859 | 全部 = 0.0 |
| 2026-07 | 1,295 | 全部 = NULL |

**证据**: 2026-06 batch（可能是 seed.py + real_pipeline.py）写入了 229,859 条全 0 的 turnover_rate。2026-07 batch 写了 NULL。写入逻辑在批次之间发生了改变。

---

## 4. 按 source 分组结果

### daily_prices 无 source 列

`daily_prices` 表**没有 `source` 列**，无法按数据源分组。但有 `source` 列的相关表：

| 表 | 记录数 | source 分布 |
|-----|--------|-----------|
| valuation_snapshots | 1,298 | baostock: 100% |
| stock_industry_snapshots | 5,532 | baostock: 100% |

### data_source_runs 审计追踪

| id | provider | type | status | rows |
|----|----------|------|--------|------|
| 1 | baostock | industry | completed | 5,532 |
| 2 | baostock | kline | completed | 1,298 |
| 3-5 | baostock | finance | completed | 11/11/11 |
| 6 | baostock | market-index | completed | 84 |
| 7 | baostock | industry | completed | 5,532 |

### refresh_job_runs (pipeline)

| id | type | status | sample_size | scores |
|----|------|--------|-------------|--------|
| 1 | real_pipeline_sample | success | 30 | 30 |
| 2 | real_pipeline_sample | success | 30 | 30 |

---

## 5. BaoStock 代码证据

### 核心文件

**文件**: `backend/app/services/data_providers/baostock_provider.py`

### fetch_kline_with_valuation（第 204-243 行）

**请求的字段**（第 216 行）:
```python
rs = self._bs.query_history_k_data_plus(
    bs_code,
    "date,open,high,low,close,volume,amount,pctChg,peTTM,pbMRQ",
    start_date=start_date,
    end_date=end_date,
    frequency=frequency,
    adjustflag="2",
)
```

### 字段映射分析

| BaoStock 字段 | 是否请求 | 映射到 | 状态 |
|-------------|---------|--------|------|
| date | ✅ | trade_date | 正常 |
| open | ✅ | open | 正常 |
| high | ✅ | high | 正常 |
| low | ✅ | low | 正常 |
| close | ✅ | close | 正常 |
| volume | ✅ | volume | 正常 |
| amount | ✅ | amount | 正常（成交额） |
| pctChg | ✅ | change_pct | 正常 |
| peTTM | ✅ | pe_ttm | 正常 |
| pbMRQ | ✅ | pb_mrq | 正常 |
| **turn** | **❌ 未请求** | **turnover_rate** | **缺失** |
| psTTM | ❌ 未请求 | - | 缺失 |
| pcfNcfTTM | ❌ 未请求 | - | 缺失 |

### DailyPriceSnapshot 结构（第 62-75 行）

```python
@dataclass
class DailyPriceSnapshot:
    symbol: str
    trade_date: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float
    change_pct: float
    pe_ttm: Optional[float] = None
    pb_mrq: Optional[float] = None
    source: str = "baostock"
    provider: str = "baostock"
```

**结论**: 
- BaoStock `DailyPriceSnapshot` **不包含 `turnover_rate` 字段**
- BaoStock `query_history_k_data_plus` **已请求 `peTTM` 和 `pbMRQ`**，但不请求 `turn`
- **不请求 `psTTM` 和 `pcfNcfTTM`**

---

## 6. provider_router 证据

**文件**: `backend/app/services/data_provider/provider_router.py`

### Fallback 链总览

| 方法 | 1st | 2nd | 3rd (public fallback) |
|------|-----|-----|----------------------|
| get_quote | Tushare | iFinD | public_provider (BaoStock) |
| get_kline | Tushare | - | public_provider |
| get_valuation | Tushare | iFinD | - |
| get_financial_indicator | Tushare | iFinD | - |
| get_concepts | cache | concept_mapping.json | - |

### 关键代码

**get_quote**（第 127-170 行）: cache_first → Tushare → iFinD → cache → public_fallback
**get_kline**（第 173-196 行）: cache_first → Tushare → cache → public_fallback
**get_valuation**（第 226-259 行）: cache_first → Tushare → iFinD → cache
**get_financial_indicator**（第 262-298 行）: cache_first → Tushare → iFinD → cache
**get_concepts**（第 301-311 行）: cache → concept_mapping.json（仅本地）

### 重要特征

- 所有路由都有 **cache_first** 优先逻辑
- Tushare 失败时 **自动 fallback** 到 iFinD/public_provider
- `force_live` 模式不 fallback
- **不会把缺失字段写成 0**（router 只读取，不写入）

---

## 7. 写入链路证据

### 写入点 1: seed.py（第 155 行）

```python
turnover_rate=round(row["turnover_rate"], 2) if not _is_nan(row.get("turnover_rate")) else 0,
```
**问题**: 缺失时写 `0` 而非 `None`

### 写入点 2: seed.py（第 608 行）

```python
turnover_rate=round(row["turnover_rate"], 2) if not _is_nan(row.get("turnover_rate")) else 0,
```
**问题**: 同上

### 写入点 3: real_pipeline.py（第 478 行）

```python
"turnover_rate": round(float(row["turnover_rate"]), 2) if row.get("turnover_rate") not in (None, "") else 0,
```
**问题**: 同上。这是最主要的写入点——pipeline 每次运行都会覆盖 turnover_rate

### dividend_yield 写入逻辑

```python
# seed.py:159 — 正确的
dividend_yield=round(row["dividend_yield"], 2) if row.get("dividend_yield") and not _is_nan(row["dividend_yield"]) else None,

# real_pipeline.py:482 — 正确的
"dividend_yield": round(float(row["dividend_yield"]), 2) if row.get("dividend_yield") not in (None, "") else None,
```

**关键**: `dividend_yield` 的缺失写 `None`（正确），但数据源从不提供该值。`turnover_rate` 缺失写 `0`（错误），且数据源也不提供真实值。

### 是否存在 upsert 覆盖风险

**是。** `real_pipeline.py` 第 465-491 行执行 UPSERT（existing 则 update，否则 insert）。如果 backfill 补入真实的 turnover_rate > 0，下一次 pipeline 运行可能将其覆盖回 `0`（因为数据源仍返回空值）。

### BaoStock enrich 不写 turnover_rate

`enrich_with_baostock.py` 写入的是 `valuation_snapshots`（pe_ttm/pb_mrq），不写 `daily_prices.turnover_rate`。

### backfill 脚本保护

`backfill_strategy_pool_market_fields.py` 有 `--no-overwrite-valid`（默认 true），**不会覆盖已有 > 0 值**。但如果 pipeline 后续运行写回 0，保护失效。

---

## 8. READY / NOT_READY 逻辑证据

**文件**: `backend/app/services/strategy_pool.py`

### 方案2: dividend_yield 阻塞（第 494-503 行）

```python
if not has_div:
    div_count = db.query(func.count(DailyPrice.id)).filter(
        DailyPrice.dividend_yield > 0
    ).scalar()
    if div_count == 0:
        not_ready_reasons.append("dividend_yield_no_history")
    else:
        not_ready_reasons.append("dividend_yield_missing_or_not_matched")
```

**逻辑**: 全库 `dividend_yield > 0` = 0 → `dividend_yield_no_history` → 方案2 NOT_READY

### 方案3: turnover_rate 阻塞（第 554-563 行）

```python
if not has_turnover:
    tr_count = db.query(func.count(DailyPrice.id)).filter(
        DailyPrice.turnover_rate > 0
    ).scalar()
    if tr_count == 0:
        not_ready_reasons.append("turnover_rate_no_history")
    else:
        not_ready_reasons.append("turnover_rate_missing_or_not_matched")
```

**逻辑**: 全库 `turnover_rate > 0` = 0 → `turnover_rate_no_history` → 方案3 NOT_READY

### READY 判断规则

| 方案 | 必需关键字段 | 当前状态 | 阻塞原因 |
|------|------------|---------|---------|
| 方案1 高盈利龙头 | quality_score + roe + pe | READY (1只) | - |
| 方案2 低估值高分红 | valuation_score + pe + **dividend_yield** | NOT_READY | dividend_yield_no_history |
| 方案3 券商弹性 | industry + trend_score + **turnover_rate** | NOT_READY | turnover_rate_no_history |
| 方案4 政策预期低位修复 | industry + pe + trend_score/risk_score | READY (2只) | - |

**是否可以改为模块级 PARTIAL_READY？**

当前设计是二值（READY/NOT_READY），无 PARTIAL_READY 状态。`dataMode=partial` 是 meta 级别的（只要有一个方案 READY 和一个方案 NOT_READY）。可以在方案级别增加 PARTIAL_READY（如"有候选但缺少字段"），但本轮不修改代码。

---

## 9. AKShare 对接可行性

| 检查项 | 结果 |
|--------|------|
| 是否已安装 | ✅ `akshare==1.18.64` |
| requirements.txt 中 | ✅ 第 17 行 |
| 是否有 provider adapter | ⚠️ 部分（`eastmoney_provider._fetch_hk_daily_akshare` 仅港股 fallback） |
| 是否有 verify 脚本 | ✅ `verify_live_data_sources.py` 有 test_akshare |
| 是否有 sector 使用 | ✅ `public_provider._akshare_sectors()` |

### AKShare 候选接口

| 接口 | 是否含 turnover_rate | 备注 |
|------|---------------------|------|
| `stock_zh_a_hist` | ❌ | 不含换手率 |
| `stock_individual_info_em` | ❓（待验证） | 东方财富个股信息 |
| `stock_zh_a_spot_em` | ❌ | 实时行情不含换手率 |
| `stock_zh_valuation_baidu` | ❌ | 百度估值不含换手率 |

### 最小新增 adapter 位置建议

如果验证 AKShare 某个接口含 turnover_rate，新增位置：

```
backend/app/data_providers/akshare_provider.py
```

参考 `baostock_provider.py` 的模式，实现类似的 Provider 类。

---

## 10. 下一轮建议

### 建议 1: 修复 3 个写入点（P0）

**文件 + 行号**:
- `backend/app/seed.py:155` → `else 0` → `else None`
- `backend/app/seed.py:608` → `else 0` → `else None`
- `backend/app/services/real_pipeline.py:478` → `else 0` → `else None`

**原因**: 防止 backfill 写入的真实 turnover_rate 被 pipeline 覆盖回 0。

### 建议 2: 接入 BaoStock turn 字段（P0）

**文件**: `backend/app/services/data_providers/baostock_provider.py` 第 216 行

**改动**: 在 `query_history_k_data_plus` 字段列表中加入 `turn`：
```python
"date,open,high,low,close,volume,amount,pctChg,peTTM,pbMRQ,turn"
```

**然后在 `DailyPriceSnapshot` 中加入 `turnover_rate: Optional[float] = None`**，并将 `turn` 映射到 `turnover_rate`。

**最后在 `enrich_with_baostock.py` 中把 `turnover_rate` 写回 `daily_prices`**（通过回填逻辑，仅写 NULL 或 0 值）。

### 建议 3: 验证 AKShare turnover 候选接口（P1）

**目标**: 搜索 AKShare 接口中含换手率字段的，作为 BaoStock turn 的补充源。

**最小验证命令**:
```python
import akshare as ak
# 候选1: stock_individual_info_em
df = ak.stock_individual_info_em(symbol="000001")
print(df.columns.tolist())  # 检查是否含 "换手率" 列
```

---

## 附录: 执行命令清单

```sql
-- 1. daily_prices 表结构
PRAGMA table_info(daily_prices);

-- 2. 数据质量统计
SELECT COUNT(*) FROM daily_prices;
SELECT COUNT(DISTINCT stock_id) FROM daily_prices;
SELECT MIN(trade_date), MAX(trade_date) FROM daily_prices;
SELECT turnover_rate, COUNT(*) FROM daily_prices GROUP BY turnover_rate;

-- 3. turnover_rate/dividend_yield 缺失
SELECT
  SUM(CASE WHEN turnover_rate IS NULL THEN 1 ELSE 0 END) AS tr_null,
  SUM(CASE WHEN turnover_rate = 0 THEN 1 ELSE 0 END) AS tr_zero,
  SUM(CASE WHEN turnover_rate > 0 THEN 1 ELSE 0 END) AS tr_positive,
  SUM(CASE WHEN dividend_yield IS NULL THEN 1 ELSE 0 END) AS dy_null,
  SUM(CASE WHEN dividend_yield > 0 THEN 1 ELSE 0 END) AS dy_positive
FROM daily_prices;

-- 4. BaoStock 代码搜索
rg "baostock|query_history_k_data_plus|turn|peTTM|pbMRQ" backend/app --glob "*.py"
```

---

## 更新记录

- 2026-07-06: 初始只读审计，生成报告
