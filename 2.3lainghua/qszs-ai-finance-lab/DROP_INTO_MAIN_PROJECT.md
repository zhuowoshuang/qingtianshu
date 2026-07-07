# qszs-akshare-lab 放入主项目说明

## 操作方式

把整个 `f:/tools/2.3lainghua/` 目录放入清数智算主项目根目录下。

例如主项目在 `f:/qszs-main/`，放完后结构：

```
f:/qszs-main/
├── (主项目原有文件)...
├── tools/
│   └── 2.3lainghua/
│       └── qszs-ai-finance-lab/
│           ├── qszs-akshare-lab/    ← 验证仓（可直接运行）
│           └── _notes/              ← 全部分析报告
```

## 目录说明

### qszs-akshare-lab/ — 核心交付物

| 路径 | 说明 |
|---|---|
| `app/akshare_provider.py` | AKShare 接口封装 (timeout/retry/sleep) |
| `app/providers/direct_http.py` | Sina + Tencent 直连 HTTP 快照 |
| `app/providers/tencent_kline.py` | Tencent 直连 A股/HK K线 + HK估值 |
| `app/market_snapshot_router.py` | 快照多源路由 (tencent→sina→kline_fallback) |
| `app/kline_router.py` | K线多源路由 (akshare→tencent) |
| `app/normalizer.py` | 字段标准化 + 代码标准化 + 单位推断 |
| `app/storage.py` | SQLite DDL + upsert + provider_stats |
| `app/data_quality.py` | READY/PARTIAL/NOT_READY + L1/L2 分级 |
| `app/report_builder.py` | Markdown 非AI数据摘要 |
| `app/config.py` | 全局配置 |
| `app/main.py` | CLI 入口 |
| `scripts/probe_akshare.py` | P0 接口探测 |
| `scripts/fetch_snapshot.py` | 快照采集 |
| `scripts/fetch_kline.py` | K线采集 |
| `scripts/audit_universe.py` | 核心池质量审计 |
| `scripts/audit_full_market_coverage.py` | 全市场覆盖审计 |
| `scripts/regression_core_data_integrity.py` | 8项回归测试 |
| `scripts/build_market_universe.py` | 全市场universe构建 |
| `data/watchlist.json` | 核心池 13A+8HK |
| `data/qszs.db` | SQLite 验证数据库 |
| `docs/core_pool_data_contract.md` | 核心池数据合同 |
| `migration_package/` | 18文件标准迁移包 |

### _notes/ — 全部分析报告

| 文件 | 内容 |
|---|---|
| `four_project_specialization_analysis.md` | 四项目术业专攻拆解 |
| `requirement_satisfaction_matrix.md` | 需求满足矩阵 |
| `p0_acceptance_failure_report.md` | AKShare spot P0 失败报告 |
| `multisource_fallback_verification_report.md` | 多源 fallback 验证 |
| `p1_kline_and_hk_data_repair.md` | K线/HK数据修复 |
| `full_market_coverage_system_report.md` | 全市场覆盖系统 |
| `migration_readiness_reverse_audit.md` | 迁移可行性反审计 |
| `p0_data_integrity_bugfix_report.md` | 数据完整性Bug修复 |
| `readiness_l2_fix_report.md` | L2 readiness 修复 |
| `content_alignment_and_migration_boundary.md` | 内容对齐与迁移边界 |
| `migration_package_build_report.md` | 迁移包生成报告 |
| `migration_package_validation_report.md` | 迁移包验收报告 |

## 迁移入口

放入主项目后，发送以下提示词给 Claude Code：

```
请读取 qszs-akshare-lab/migration_package/NEXT_MIGRATION_PROMPT.md 并执行第一阶段迁移。
```

或直接复制 `migration_package/NEXT_MIGRATION_PROMPT.md` 的内容发送。

## 当前验证状态

- A股核心池 13/13 = L2_ANALYZABLE
- 港股核心池 8/8 = L2_ANALYZABLE_WITH_PB_MISSING
- L3_REPORTABLE = 0
- 8项回归测试全部通过
- 港股 PB 全部 NULL (NOT_SUPPORTED_BY_PROVIDER)
- 全市场 8313 只已登记，8292 只 NOT_CHECKED

## 依赖

```
pip install akshare pandas tenacity
```
