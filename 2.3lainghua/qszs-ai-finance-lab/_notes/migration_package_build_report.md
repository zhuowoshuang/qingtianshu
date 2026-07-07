# qszs-akshare-lab 标准迁移包生成报告

> 生成时间: 2026-07-07
> 这不是实际迁移 — 这是标准化迁移合同文档集

---

## 1. 生成文件清单 (18 个)

```
migration_package/
├── README.md                          # 迁移包说明
├── MIGRATION_SCOPE.md                 # 迁移范围定义
├── DATA_CONTRACT.md                   # 核心字段合同
├── API_CONTRACT.md                    # 7 个 API 合同
├── DB_SCHEMA_CONTRACT.md              # 8 张表 DDL 合同
├── FRONTEND_CONTENT_RULES.md          # 5 个页面内容规则
├── BACKEND_INTEGRATION_PLAN.md        # 3 阶段接入计划
├── MIGRATION_CHECKLIST.md             # 迁移验收清单
├── ACCEPTANCE_SQL.md                  # 10 条验收 SQL
├── ROLLBACK_PLAN.md                   # 回滚方案
├── RISKS_AND_LIMITATIONS.md           # 风险与限制
├── files_manifest.json                # 文件迁移清单
└── sample_payloads/
    ├── core_pool_readiness.json       # 21只 readiness分布
    ├── stock_snapshot.json            # 600519 + 00700 快照
    ├── stock_kline.json               # 600519 最近5日K线
    ├── valuation.json                 # 600519 + 00700 估值
    ├── data_quality.json              # 600519 + 00700 质量
    └── provider_stats.json            # 4 provider 统计
```

---

## 2. 当前可迁移能力

| 能力 | 覆盖 | 迁移等级 |
|---|---|---|
| A股核心池快照+K线+估值 | 13/13 | SAFE_TO_MIGRATE |
| 港股核心池快照+K线+PE+市值 | 8/8 | SAFE_TO_MIGRATE |
| Provider 稳定性统计 | 4 providers | SAFE_TO_MIGRATE |
| Readiness 分级 (L1/L2/L2_PB_MISSING) | 21/21 | MIGRATE_WITH_ADAPTER |
| 非AI数据摘要报告 | 21/21 | MIGRATE_WITH_ADAPTER |

## 3. 当前不可迁移能力

L3_REPORTABLE, 港股PB, 全市场真实覆盖, 财务/新闻/公告/研报, AI报告, 信号, 回测 — 全部不可迁移。

## 4. API 合同摘要

| Endpoint | 用途 | 阶段 |
|---|---|---|
| GET /api/core-pool/readiness | 核心池21只 readiness 分布 | 1 |
| GET /api/stocks/{m}/{c}/snapshot | 单股快照 | 2 |
| GET /api/stocks/{m}/{c}/kline | 日K线 | 2 |
| GET /api/stocks/{m}/{c}/valuation | 估值字段 | 2 |
| GET /api/stocks/{m}/{c}/data-quality | 数据质量 | 2 |
| GET /api/provider-stats | Provider 健康 | 2 |
| GET /api/reports/{m}/{c}/data-summary | Markdown 数据摘要 | 3 |

## 5. DB 合同摘要

| 表 | 用途 | 关键约束 |
|---|---|---|
| snapshots | 快照行情+估值 | PRIMARY KEY(market,code), code非空 |
| kline_daily | 日K线 | PRIMARY KEY(market,code,date,adjust), **code非空校验** |
| data_quality | 质量状态 | PRIMARY KEY(code,market), readiness_level |
| provider_stats | 稳定性统计 | PRIMARY KEY(provider,market,type) |
| market_universe | 全市场登记 | code6位(A)/5位(HK), raw_code保留 |
| coverage_audit_summary | 双口径覆盖率 | checked_coverage_pct + universe_coverage_pct |

## 6. 前端内容规则摘要

| 页面 | 关键规则 |
|---|---|
| 股票列表 | 核心池可点击, 其余灰色+NOT_CHECKED |
| 个股详情 | 快照+K线+估值+缺失标注, 无AI/财务/信号 |
| 报告 | Markdown数据摘要, 无AI观点/投资建议 |
| Dashboard | 核心池状态, 无全市场覆盖地图 |
| 数据中心 | 双口径覆盖率, 不能只说"已覆盖" |

## 7. 核心样例 Payload

### 600519 (A股) — L2_ANALYZABLE
```json
{
  "code": "600519", "market": "A",
  "price": 1194.92, "pe_ratio": 18.06, "pb_ratio": 6.41,
  "total_market_cap": 1493700000000.0,
  "readiness": "L2_ANALYZABLE"
}
```

### 00700 (港股) — L2_ANALYZABLE_WITH_PB_MISSING
```json
{
  "code": "00700", "market": "HK",
  "price": 469.40, "pe_ratio": 17.14, "pb_ratio": null,
  "pb_reason": "NOT_SUPPORTED_BY_PROVIDER",
  "readiness": "L2_ANALYZABLE_WITH_PB_MISSING"
}
```

---

## 8. 未来放入清数智算主目录后的使用方式

1. 将 `migration_package/` 复制到 `docs/migration/v1_core_pool/`
2. 按 BACKEND_INTEGRATION_PLAN.md 分三阶段执行
3. 每阶段前运行 `regression_core_data_integrity.py`
4. 每阶段后运行 ACCEPTANCE_SQL.md 中的 SQL
5. 失败按 ROLLBACK_PLAN.md 回滚
6. 全部通过后勾选 MIGRATION_CHECKLIST.md

## 9. 仍然不能做的事

- 不能宣称已迁移 — 这只是合同文档, 不是真实迁移
- 不能宣称全市场覆盖 — 8292/8313 = NOT_CHECKED
- 不能生成 AI 报告 — L3=0
- 不能做财务/新闻/公告/研报 — 数据链路未打通
- 不能给投资建议 — 验证仓不涉及

## 10. 下一步建议 (不超过 3 项)

1. **主项目放入后执行阶段1**: 接入 readiness badge, 只显示核心池21只状态
2. **主项目文案全局改造**: 搜索替换"实时→快照", "AI投研→隐藏", "买入/卖出→删除"
3. **港股PB决策**: 接受长期缺失(产品层标注) 或 接入 yfinance probe

---

## 最终结论

| 问题 | 答案 |
|---|---|
| 这个迁移包是否等于已经迁移? | **否。** 这是合同文档集, 不是真实迁移。 |
| 未来主目录放入后, 第一轮应该迁什么? | **Readiness badge** (阶段1) |
| 当前是否允许迁 AI/财务/新闻/信号/回测? | **否。** 全部数据链路未打通。 |
| 当前是否允许宣称全市场覆盖? | **否。** 8292/8313 = NOT_CHECKED。 |
