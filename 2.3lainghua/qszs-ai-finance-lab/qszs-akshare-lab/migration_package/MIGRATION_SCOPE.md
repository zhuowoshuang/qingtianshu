# 迁移范围定义

## 可迁移 (SAFE_TO_MIGRATE)

| 模块 | 源文件 | 说明 |
|---|---|---|
| market_snapshot_router | `app/market_snapshot_router.py` | A股 tencent→sina→kline_fallback, HK tencent_hk→sina_hk→kline_fallback |
| kline_router | `app/kline_router.py` | A股 akshare→tencent, 港股 akshare→tencent |
| normalizer | `app/normalizer.py` | 字段映射, 安全类型转换, 代码标准化, 缺失字段校验 |
| storage schema | `app/storage.py` (DDL部分) | snapshots, kline_daily, data_quality, provider_stats 表结构 |
| direct_http providers | `app/providers/direct_http.py`, `app/providers/tencent_kline.py` | Sina/Tencent 直连 HTTP 接口 |

## 需适配后迁移 (MIGRATE_WITH_ADAPTER)

| 模块 | 需适配项 |
|---|---|
| storage upsert 逻辑 | SQLite `INSERT ... ON CONFLICT` → PostgreSQL `INSERT ... ON CONFLICT` 或 `MERGE` |
| data_quality L1/L2 | 当前依赖 SQLite 直连, 需抽象为独立服务或 API |
| report_builder (非AI) | Markdown 输出格式可保留, 但需对接主项目报告系统 |
| provider_stats | 表结构通用, 写入逻辑需适配主项目 ORM |

## 不可迁移 (DO_NOT_MIGRATE)

| 模块 | 原因 |
|---|---|
| ai_report.py | 未实现, L3_REPORTABLE=0 |
| 财务相关 | 接口已 probe 但从未采集入库 |
| 新闻/公告/研报 | 同上 |
| 全市场覆盖声明 | 8292/8313 = NOT_CHECKED |
| 港股 PB 分析 | 0/8, NOT_SUPPORTED_BY_PROVIDER |
| 买入/卖出/目标价 | 验证仓不涉及投资建议 |
| 信号系统/回测 | 未实现 |

## 远期阶段 (FUTURE_PHASE)

| 模块 | 前置条件 |
|---|---|
| 财务指标采集 | 需先完成 A股 financial probe 真实字段验证 |
| 新闻/公告/研报 | 需先完成接口入库 + 字段完整性审计 |
| AI 报告 (L3) | 需财务/新闻/公告数据 + LLM API 接入 |
| 港股 PB | 需 yfinance 或其他源补充 |
| 全市场扩展 | 需扩样审计(100→500→全部) |
