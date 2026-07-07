# qszs-akshare-lab 迁移可行性反审计报告

> 审计时间: 2026-07-07
> 审计方式: 只读 traces — SQL 逐表查询 + 源码逐行对照
> 前提: 本轮不修复任何代码, 只输出真实判断

---

## 1. "全市场覆盖证明系统"到底证明了什么？

### 残酷真相表

| 层级 | A股数量 | 港股数量 | 真实含义 | 可用于主项目 |
|---|---|---|---|---|
| **REGISTERED** (universe) | 5526 | 2787 | 已登记代码列表, 来自 Sina spot 全量拉取一次 | ⚠️ 仅作参考目录 |
| **SNAPSHOT_FETCHED** | **13** | **8** | 核心池 21 只有实际快照 | ✅ 核心池已验证 |
| **KLINE_FETCHED** | **1** | **1** | K线数据因 code 字段为空, 21 只互相覆盖, 仅剩最后写入的 1只/市场 | ❌ **严重 BUG** |
| **VALUATION_FETCHED** (PE/市值) | 13 | 8 | 均通过 snapshot 获取 | ✅ (A股含 PB, 港股缺 PB) |
| **QUALITY_ASSESSED** | 0 (A) / 8 (HK) | 0 (A) / 8 (HK) | A股因 code 格式不匹配全部 NO_RECORD | ❌ A股全空 |
| **L1_BROWSABLE** | **0** | 8 | 仅港股 8 只正确标记 | ❌ A股应为13 |
| **L2_ANALYZABLE** | **0** | **0** | 无股票达到(需 K线 >=60) | ❌ 应为21只 |
| **NOT_CHECKED** | 5526 | 2779 | 除核心池外的全部非检查股票 | ⚠️ 诚实, 但夹杂了被误标的核心池 |

### 实际拥有数据 vs 声称拥有数据

| 指标 | 声称 | 实际 | 差距原因 |
|---|---|---|---|
| A股核心池 K线验证 | 13/13 OK | 仅 1/13 数据完整 | **K线 code 字段为空, 21只覆盖为1只** |
| A股 L1_BROWSABLE | 0 (报告说需修复) | 应为 13 | **universe code `sh600519` ≠ snapshot code `600519`** |
| 港股 core | 8/8 | 8/8 | 代码格式一致, 港股市值/PE 正确入库 |

---

## 2. coverage_audit_summary 是否有误导风险？

### 逐字段审计

| 字段 | 当前算法 | 是否误导 | 建议算法 |
|---|---|---|---|
| `coverage_pct` | `available / total × 100` | ⚠️ 极度误导 — A股 0% 不是因为没数据, 而是因为 code 格式不匹配导致 `available=0` | `available / checked × 100` (分母 = 实际检查过的股票) |
| `available_count` | COUNT(is_available=1) | ⚠️ 误导 — A股=0 是因为查询不到, 不是真没有 | 应先修复 code 格式一致性问题 |
| `missing_count` | `missing + not_checked` | ⚠️ 误导 — 把 5526 条 NOT_CHECKED 和 0 条真缺失混在一起 | 拆成 `not_checked_count` + `truly_missing_count` |
| `ready_count` | = `available_count` | ❌ 完全错误 — 有 snapshot ≠ READY | READY 需要 K线+估值双重验证 |

### 实际数据验证

```
A股 price 字段:
  total_symbols=5526, available_count=0 ← 但 snapshots 表实际有 13 条!
  原因: auditor 查 snap_map[("A", "sh600519")], 而快照存的是 code="600519"
  → 5526 条全部 NOT_CHECKED (正确)
  → 但 13 条核心池也被标记 NOT_CHECKED (错误)
```

---

## 3. Readiness Level 错误 — 根因分析

### 核心池 21 只审计

| Code | Market | Snapshot | Kline(bars) | Valuation | 当前 Readiness | 应 Readiness | 错误原因 |
|---|---|---|---|---|---|---|---|
| 600519 | A | ✅ price=1194.92 | ❌ bars=0 (code='') | ✅ PE=18.06 | NO_RECORD | L2_ANALYZABLE | **双重BUG**: (1) code格式不匹配导致lookup失败 (2) kline code为空导致数据丢失 |
| 600036 | A | ✅ price=37.65 | ❌ bars=0 (code='') | ✅ PE=6.30 | NO_RECORD | L2_ANALYZABLE | 同上 |
| 601012 | A | ✅ price=12.32 | ❌ bars=0 (code='') | ✅ PE=-13.51 | NO_RECORD | L2_ANALYZABLE | 同上 |
| 00700 | HK | ✅ price=469.4 | ❌ bars=0 (code='') | ✅ PE=17.14 | L1_BROWSABLE | L2_ANALYZABLE | code格式一致(snap查得到), 但kline code为空 |
| 09988 | HK | ✅ | ❌ | ✅ PE=15.95 | L1_BROWSABLE | L2_ANALYZABLE | 同上 |
| 01810 | HK | ✅ | ❌ | ✅ PE=13.24 | L1_BROWSABLE | L2_ANALYZABLE | 同上 |

**13只A股: 全部 NO_RECORD**  
**8只港股: 全部 L1_BROWSABLE**

### 根因链

```
BUG #1: Universe code ≠ Snapshot code (A-shares only)
  └── 来源: ak.stock_zh_a_spot() 返回 "sh600519", storage 存 "600519"
  └── 影响: audit_full_market_coverage.py 的 snap_map 查询全空
  └── 位置: audit_full_market_coverage.py LINE 54-56

BUG #2: Kline code field EMPTY for all records
  └── 来源: normalizer.normalize_kline() 不传 code 字段
  └── 位置: kline_router.py LINE 42-47 的 raw records 没有 code key
  └── 影响: 21只→只存1只(PRIMARY KEY (market,code,date,adjust) 中 code='')
  └── 数据丢失: 20/21 只股票的 K线被静默覆盖

BUG #3: 两个 BUG 叠加 → L2=0
  └── A股: K线丢失 + snapshot查不到 → NO_RECORD
  └── 港股: K线丢失 + snapshot查得到 → L1_BROWSABLE
  └── 没有一个能到 L2
```

---

## 4. 当前系统能不能支撑迁移回清数智算？

| 模块 | 判定 | 迁移风险 | 前置修复 | 说明 |
|---|---|---|---|---|
| **provider fallback router** (market_snapshot_router) | NEEDS_FIX_BEFORE_MIGRATION | 低 | 无 | 代码逻辑正确, 接口路径已验证, 可直接迁 |
| **kline_router** | **DO_NOT_MIGRATE_NOW** | 🔴 **极高** | **修复 BUG #2** | K线 code 字段为空导致数据丢失 — 迁过去就是假功能 |
| **normalizer** | NEEDS_FIX_BEFORE_MIGRATION | 中 | 修复 kline code 传递 | 快照标准化已通过验证, K线标准化有 code 丢失 bug |
| **storage schema** | READY_TO_MIGRATE | 低 | 增加 code 格式一致性约束 | 表结构设计合理, upsert 已验证, 但主项目需改为 PostgreSQL |
| **data_quality** | **DO_NOT_MIGRATE_NOW** | 🔴 **极高** | 修复 BUG #1+2 | 当前输出的 readiness 全部错误, 迁过去会导致主项目误判数据可用性 |
| **report_builder** | READY_TO_MIGRATE | 低 | 无 | 纯展示逻辑, 从 storage 读数据后生成 Markdown, 无数据破坏风险 |
| **provider_stats** | READY_TO_MIGRATE | 低 | 无 | 独立的统计表, 数据真实, 无 bug |
| **market_universe** | NEEDS_FIX_BEFORE_MIGRATION | 中 | **code 格式标准化** | 5000+ A股代码带 sh/sz/bj 前缀, 必须与 snapshot/kline 的纯净代码统一 |
| **field_coverage** | **DO_NOT_MIGRATE_NOW** | 🔴 高 | 修复 BUG #1 | 91443 条记录中 A股部分全部因 code 不匹配导致 available=0 |
| **coverage_audit_summary** | **DO_NOT_MIGRATE_NOW** | 🔴 高 | 修复 BUG #1 + 拆分口径 | 22 条汇总全部基于错误输入, 覆盖率全为 0% |
| **full_market_coverage_audit report** | **DO_NOT_MIGRATE_NOW** | 🔴 高 | 依赖以上全部修复 | 报告中的"核心池已通过验证"与"全市场 NOT_CHECKED"自相矛盾 |

### 真实可迁移模块: 仅 3/11

```
READY_TO_MIGRATE:       storage schema, report_builder, provider_stats
NEEDS_FIX:              snapshot_router, normalizer, market_universe
DO_NOT_MIGRATE_NOW:     kline_router, data_quality, field_coverage,
                        coverage_audit_summary, audit report
```

---

## 5. 迁移回清数智算最大风险 (Top 10)

| # | 风险 | 等级 | 影响 | 验证方式 | 修复方式 |
|---|---|---|---|---|---|
| 1 | **K线数据静默丢失** (code='' 导致覆盖) | 🔴 CRITICAL | 主项目 K线功能为假功能 — 显示有数据但只有1只股票的 | `SELECT code, COUNT(*) FROM kline_daily` | kline_router 传 code 给 normalizer |
| 2 | **Readiness 全部错误** | 🔴 CRITICAL | 主项目"数据可用"灯全绿但实际无数据 | core pool audit | 修复 BUG #1+2, 重跑 audit |
| 3 | **全市场 NOT_CHECKED 可能被误读** | 🔴 高 | 产品可能宣称"已覆盖 8000+ 只" | 审计报告口径审查 | 拆 checked/universe 两个口径 |
| 4 | **港股 PB 缺失** | 🟡 中 | 港股估值分析缺 PB | SELECT pb_ratio FROM snapshots WHERE market='HK' | yfinance / 港股财务 |
| 5 | **Universe code 格式不一致** | 🔴 高 | A股 5526 条与 snapshot/kline 无法关联 | `sh600519` vs `600519` | 在 build_market_universe 中 normalize code |
| 6 | **免费源稳定性** | 🟡 中 | 东财接口间歇不可用, 腾讯接口延迟高 | provider_stats 表 | 已有 fallback 路由, 需持续监控 |
| 7 | **A股/港股交易日历差异** | 🟢 低 | 港股K线 freshness 判断用 A股日历会误报 STALE | compare calendars | 分市场判断 |
| 8 | **数据延迟** | 🟢 低 | 腾讯K线可能延迟到 T+2 | `latest_trade_date` vs `today` | 已在 data_quality 中记录 |
| 9 | **字段单位 INFERRED** | 🟡 中 | 市值/成交额单位假设错误会导致分析偏差 | 交叉验证 3 源 | probe 阶段多源对照后改 CONFIRMED |
| 10 | **K线 adjust 未统一记录** | 🟢 低 | kline_daily 有 adjust 字段但 normalizer 可能不传 | `SELECT DISTINCT adjust FROM kline_daily` | normalizer 必须传 adjust |

---

## 6. 重新定义主项目迁移门槛

| 迁移门槛 | 当前满足 | 不满足原因 | 修复方式 |
|---|---|---|---|
| 核心池 21 只 readiness 100% 正确 | ❌ | A股 13/13 = NO_RECORD (code mismatch), K线 21/21 数据丢失 (code='') | 1. universe normalize code 2. kline normalizer 传 code |
| A股 L2 >= 13/13 | ❌ | 当前 L2=0 | 修复 BUG #1+2 后重跑 |
| 港股 L1 >= 8/8, L2 >= 6/8 | ⚠️ 部分 | L1=8/8 ✅, L2=0/8 ❌ | K线 code 修复后 L2 应为 8/8 |
| NOT_CHECKED ≠ NOT_READY 分离 | ❌ | 当前全部混在一起 | audit 脚本拆口径 |
| field_coverage 拆 checked/universe | ❌ | 未拆分 | 新增 `checked_total` 字段 |
| data_quality 不与覆盖审计互相覆盖 | ❌ | audit_full_market 覆盖了之前的 audit_universe 结果 | 核心池和全市场分开跑 |
| 所有迁移模块有测试脚本 | ❌ | 当前无任何测试 | 至少 probe_akshare.py 可作 smoke test |
| K线 code 不为空 | ❌ | SELECT DISTINCT code FROM kline_daily → 只有 '' | kline_router 传 code |

### 当前状态: 0/8 门槛满足

---

## 7. 下一轮到底应该做什么？

### 优先级排序 (仅3项)

| 优先级 | 任务 | 必须吗 | 为什么 | 不做会怎样 |
|---|---|---|---|---|
| **P0** | **修复 BUG #2: K线 code 为空** | 🔴 必须 | 最大的数据完整性 bug, 21 只 K线互相覆盖只剩 1 只。不修则整个 kline_daily 表是废的 | K线功能 = 假功能, 无法迁移 |
| **P0** | **修复 BUG #1: Universe code 格式统一** | 🔴 必须 | A股 5526 条 universe 代码带 `sh/sz/bj` 前缀, 与 snapshot/kline 的纯净 6 位代码不匹配。不修则 coverage/readiness 全部 0 | 全市场覆盖审计报告完全错误 |
| **P1** | **重跑完整管线 + 审计 + 验证** | 🟡 必须 | 修复后必须重新: universe → snapshot → kline → audit_universe → audit_full_market → report | 不能信任之前任何数据 |

### 明确不该做的

- ❌ 做 UI
- ❌ 做 AI 报告
- ❌ 扩展数据源
- ❌ 全市场采集
- ❌ 迁移代码到清数智算 (数据都是坏的, 迁过去干嘛?)
- ❌ 补充港股 PB (bugs 不修, 补了 PB 也查不到)
- ❌ 做小批量扩样审计 (bugs 不修, 扩多少坏多少)

---

## 8. 最终结论

### 1. 当前"全市场覆盖证明系统"是否可以证明全市场数据都有?

**不能。** 它只证明了:
- ✅ 能把 8313 只股票名字写进数据库 (universe 登记)
- ✅ 核心池 21 只有快照 + 估值字段 (通过 tencent/sina 直连)
- ❌ K线数据已损坏 (21→1只, code 字段为空)
- ❌ A股覆盖率审计完全错误 (code 格式不匹配)
- ❌ 全市场 8292 只没有任何数据 (NOT_CHECKED)

**这不是"覆盖证明系统", 这是"登记+21只抽样验证系统"。**

### 2. 当前是否可以迁移到清数智算主项目?

**绝对不可以。** 当前状态迁移会发生:
- 主项目 K线页面显示"有数据"但只有 1 只股票的真实 K线
- 主项目数据质量灯全绿 (READY) 但实际为假
- 主项目覆盖面板显示"8000+ 只已接入"但 99.7% 是 NOT_CHECKED
- 港股估值页面 PB 栏全部为空

### 3. 哪些模块可以先迁?

``` 
可以迁 (只读模块): report_builder, provider_stats, storage schema
需修复后迁:     snapshot_router, normalizer (K线部分除外), market_universe
现在绝对不能迁: kline_router, data_quality, field_coverage, coverage_audit_summary
```

### 4. 哪些模块绝对不能现在迁?

`kline_router` + `normalizer` (K线部分) — 有数据破坏 bug。

`data_quality` — 所有 readiness level 错误。

`field_coverage` + `coverage_audit_summary` — A股部分全部基于错误输入。

### 5. 如果只做下一轮, 应该先修什么?

**P0: 修复 2 个导致数据丢失和误判的 bugs, 然后重跑全管线验证。**

具体:
1. `kline_router.py`: 在 raw records 中增加 `code` 字段
2. `build_market_universe.py`: 对 A股代码做 `normalize_symbol(code, "A")` 去前缀
3. 删 DB, 从 universe→snapshot→kline→audit_universe→audit_full_market 重跑
4. SQL 验证: `SELECT code, COUNT(*) FROM kline_daily GROUP BY code` 应为 21 行
5. SQL 验证: core pool readiness 应为 13×L2 + 8×L2

### 6. 如果 readiness 不修, 主项目会出现什么假功能风险?

```
假功能 #1: K线图表 → 选股页面显示 21 只可选, 实际只有 1 只有 K线数据
假功能 #2: 数据质量面板 → 全部显示"未检查", 误以为系统还没跑过
假功能 #3: 估值分析 → A股显示正常, 港股 PB 栏为空但无说明
假功能 #4: 覆盖地图 → 显示 8000+ 只"已接入"但用户点进去任何一只非核心股都是"无数据"
假功能 #5: 数据刷新 → 用户点"刷新K线", 21 只又互相覆盖成 1 只, 越刷新越少
```

---

> **反审计结论**: 当前 qszs-akshare-lab 有 **2 个数据破坏级 bugs** (K线 code 为空 + Universe code 格式不匹配), 导致 K线数据静默丢失, 覆盖率审计完全错误。在修复这 2 个 bugs 并重跑全管线验证前, **绝对不能迁移任何数据或功能到清数智算主项目。**
