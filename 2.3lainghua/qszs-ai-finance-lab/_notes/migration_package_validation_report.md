# qszs-akshare-lab 迁移包验收报告

> 验收时间: 2026-07-07
> 验收方式: 只读 — 文件完整性/合同一致性/SQL可执行性/payload真实性
> 本轮范围: 只验收 migration_package，不迁移主项目

---

## 1. 验收范围

本轮仅验收 `qszs-akshare-lab/migration_package/` 是否可作为未来清数智算主项目迁移的标准交付物。未修改 app/、scripts/、数据库、参考项目。

---

## 2. 文件完整性检查

| 文件 | 存在 | 非空 | 需修正 | 修正说明 |
|---|---|---|---|---|
| README.md | ✅ | ✅ (2219B) | ✗ | — |
| MIGRATION_SCOPE.md | ✅ | ✅ (1935B) | ✗ | — |
| DATA_CONTRACT.md | ✅ | ✅ (3309B) | ✗ | — |
| API_CONTRACT.md | ✅ | ✅ (3808B) | ✅ 已修 | 增加"示意值"说明, 防止与实时快照混淆 |
| DB_SCHEMA_CONTRACT.md | ✅ | ✅ (3390B) | ✗ | — |
| FRONTEND_CONTENT_RULES.md | ✅ | ✅ (2936B) | ✗ | — |
| BACKEND_INTEGRATION_PLAN.md | ✅ | ✅ (1952B) | ✗ | — |
| MIGRATION_CHECKLIST.md | ✅ | ✅ (2061B) | ✗ | — |
| ACCEPTANCE_SQL.md | ✅ | ✅ (2505B) | ✗ | — |
| ROLLBACK_PLAN.md | ✅ | ✅ (923B) | ✗ | — |
| RISKS_AND_LIMITATIONS.md | ✅ | ✅ (1392B) | ✗ | — |
| files_manifest.json | ✅ | ✅ (4173B) | ✗ | — |
| sample_payloads/core_pool_readiness.json | ✅ | ✅ (3851B) | ✗ | — |
| sample_payloads/stock_snapshot.json | ✅ | ✅ (2366B) | ✗ | — |
| sample_payloads/stock_kline.json | ✅ | ✅ (5285B) | ✗ | — |
| sample_payloads/valuation.json | ✅ | ✅ (618B) | ✗ | — |
| sample_payloads/data_quality.json | ✅ | ✅ (502B) | ✗ | — |
| sample_payloads/provider_stats.json | ✅ | ✅ (791B) | ✗ | — |
| NEXT_MIGRATION_PROMPT.md | ✅ | ✅ (新增) | ✗ | — |

**结论: 19/19 文件完整，非空。**

---

## 3. 合同一致性检查 (12 条核心口径)

| # | 口径 | 一致? | 涉及文件 | 问题 | 修正 |
|---|---|---|---|---|---|
| 1 | 只支持核心池 21 只 | ✅ | README/MIGRATION_SCOPE/DATA_CONTRACT/FRONTEND | — | — |
| 2 | 只支持 snapshot/kline/valuation/dq/provider/report | ✅ | 全部 | — | — |
| 3 | 不支持财务/新闻/公告/研报/AI/信号/回测 | ✅ | 全部 | — | — |
| 4 | L3_REPORTABLE 关闭 | ✅ | 全部 | — | — |
| 5 | 非核心池=NOT_CHECKED | ✅ | README/DATA_CONTRACT/FRONTEND/CHECKLIST | — | — |
| 6 | 港股 PB 缺失, 不伪造 | ✅ | DATA_CONTRACT/API_CONTRACT/FRONTEND/RISKS | — | — |
| 7 | 港股 PB 前端显式提示 | ✅ | FRONTEND/DATA_CONTRACT/API_CONTRACT | — | — |
| 8 | 不宣称全市场覆盖 | ✅ | 全部 | — | — |
| 9 | 只能说快照/准实时 | ✅ | README/RISKS/FRONTEND | — | — |
| 10 | 不输出买卖/目标价 | ✅ | DATA_CONTRACT/API_CONTRACT/FRONTEND | — | — |
| 11 | 第一轮只迁 readiness badge | ✅ | BACKEND/CHECKLIST/NEXT_PROMPT | — | — |
| 12 | 迁移包≠已迁移 | ✅ | README/NEXT_PROMPT | — | — |

**结论: 12/12 口径完全一致，无矛盾。**

---

## 4. Sample Payloads 真实性检查

| Payload | 有效? | 样例股票 | 主要字段 | 问题 | 修正 |
|---|---|---|---|---|---|
| core_pool_readiness.json | ✅ | 21只 | L2=13, L2_PB_MISSING=8 | — | — |
| stock_snapshot.json | ✅ | 600519+00700 | price/PE/PB/市值/provider | — | — |
| stock_kline.json | ✅ | 600519 | OHLCV×5 | — | — |
| valuation.json | ✅ | 600519+00700 | PE/PB/市值 | — | — |
| data_quality.json | ✅ | 600519+00700 | L2_ANALYZABLE/L2_PB_MISSING | — | — |
| provider_stats.json | ✅ | 4 providers | 成功率100% | — | — |

**DB 交叉验证**: 全部字段值与当前 `qszs.db` 一致 (price/PE/PB/市值数值匹配, 00700 pb_ratio=null)。

**禁止关键词检查**: buy/sell/target_price/position_size/ai_conclusion/financial_analysis/news_summary — 全部 payload 中未出现。

**结论: 6/6 payload 真实有效。**

---

## 5. ACCEPTANCE_SQL 可执行性检查

| SQL# | 目的 | 可执行? | 当前结果 | 符合预期? |
|---|---|---|---|---|
| 1 | readiness分布 | ✅ | L2=13, L2_PB=8, NOT_READY=8292 | ✅ |
| 2 | Kline code空值 | ✅ | 0 | ✅ |
| 3 | Kline 21只分组 | ✅ | 21 distinct codes, 全部>=159 bars | ✅ |
| 4 | L3_REPORTABLE=0 | ✅ | 0 | ✅ |
| 5 | HK PB null | ✅ | 8/8 null | ✅ |
| 6 | NOT_CHECKED数量 | ✅ | 8292 | ✅ |
| 7 | provider_stats | ✅ | tencent_a:13/0, tencent_hk:8/0 | ✅ |
| 8 | Coverage双口径 | ✅ | A:checked=100%, universe=0.2%; HK:checked=100%, universe=0.3% | ✅ |
| 9 | A-share code无前缀 | ✅ | 0 | ✅ |
| 10 | 快照完整性 | ✅ | A=13, HK=8 | ✅ |

**结论: 10/10 SQL 可执行，结果全部符合预期。**

---

## 6. files_manifest.json 校验

| 分类 | 数量 | 合理? | 检查结果 |
|---|---|---|---|
| safe_to_migrate | 7 | ✅ | market_snapshot_router, kline_router, normalizer, direct_http, tencent_kline, storage(DDL+upsert), regression — 无AI/财务/信号 |
| migrate_with_adapter | 2 | ✅ | data_quality(L1/L2), report_builder(非AI) — 需适配主项目DB |
| do_not_migrate | 2 | ✅ | ai_report(空壳), akshare_provider(spot_em) — 正确排除 |
| future_phase | 2 | ✅ | fetch_financials, ai_report(实现后) — 正确标记远期 |

**检查通过项**:
- ✅ AI/财务/新闻/公告/研报/信号/回测 不在 safe_to_migrate
- ✅ data_quality 标注 L1/L2 可迁, L3 不可迁
- ✅ report_builder 标注非AI部分可迁
- ✅ 全市场覆盖声明不在 safe_to_migrate
- ✅ 港股 PB 分析不在 safe_to_migrate

**结论: files_manifest.json 分类合理。**

---

## 7. NEXT_MIGRATION_PROMPT.md 生成情况

**已生成** (`migration_package/NEXT_MIGRATION_PROMPT.md`)，包含:

- 四阶段完整可复制提示词
- 第一阶段: 只读定位主项目, 输出差异审计
- 第二阶段: 对照 migration_package, 输出迁移匹配报告
- 第三阶段: 只迁 readiness badge, 明确禁止迁 AI/财务/K线/报告
- 第四阶段: 验收与回滚, 失败不得进入下一阶段
- 明确禁止文案: "全市场已覆盖"/"实时行情"/"券商级数据"/"AI投研"/"买入/卖出"
- 明确禁止行为: 一上来就迁 K线、报告

---

## 8. 是否可以作为未来迁移交付物

**有条件可以。** 条件:
1. 主项目放入当前大文件夹后, 先执行 NEXT_MIGRATION_PROMPT.md 第一阶段 (只读定位)
2. 确认主项目 API/DB/前端与 migration_package 合同对接可行
3. 先迁 readiness badge (阶段1), 不要在阶段1就迁 K线/报告

---

## 9. 仍然不能做的事

- ❌ 不能迁 AI 报告 — L3_REPORTABLE=0, ai_report.py 未实现
- ❌ 不能迁财务分析 — ROE/EPS等未采集
- ❌ 不能迁新闻/公告/研报 — 数据链路未打通
- ❌ 不能迁信号/回测 — 未实现
- ❌ 不能宣称全市场覆盖 — 8292/8313 = NOT_CHECKED
- ❌ 不能宣称券商级实时行情 — 公开免费接口
- ❌ 不能生成投资建议 — 验证仓不涉及
- ❌ 不能隐藏港股 PB 缺失 — 必须显式提示

---

## 10. 下一步建议 (不超过 3 项)

1. **主项目放入后执行 readiness badge 迁移** — 按 NEXT_MIGRATION_PROMPT.md 四阶段执行, 只迁 data_quality 状态, 这是最低风险起点

2. **主项目文案全局搜索替换** — 删除 "实时行情/AI投研/全市场覆盖/买入卖出/目标价" 等未验证表述

3. **港股 PB 决策** — 接受长期缺失(产品层标注) 或 接入 yfinance `priceToBook` probe (不做迁移, 只做探测定性)

---

## 最终结论

| 问题 | 答案 |
|---|---|
| 1. 迁移包是否完整? | **是。** 19/19 文件存在且非空。 |
| 2. 文档之间是否一致? | **是。** 12 条核心口径全部一致，无矛盾。API_CONTRACT 已增加示意值说明。 |
| 3. 样例 payload 是否真实? | **是。** 全部字段值与当前 DB 一致，00700 pb_ratio=null。无禁止关键词。 |
| 4. SQL 是否可执行? | **是。** 10/10 条 SQL 可执行，结果全部符合预期。 |
| 5. 是否可以等主项目放入后进入 readiness badge 迁移? | **可以。** 按 NEXT_MIGRATION_PROMPT.md 执行。 |
| 6. 是否仍然禁止迁 AI/财务/新闻/公告/研报/信号/回测? | **是。** 全部禁止。 |
| 7. 未来主项目放入后, 第一轮应该迁什么? | **readiness badge。** 只迁 data_quality 状态, 不迁 K线/报告/AI。 |
