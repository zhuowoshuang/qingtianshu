# 后端接入计划 (3 阶段)

## 阶段 1: Readiness Badge

**目标**: 主项目股票列表显示核心池 readiness badge

**修改范围**:
- 主项目 API: 新增 `GET /api/core-pool/readiness`
- 主项目 DB: 新建 `data_quality` 表
- 前端: 股票列表增加 readiness badge 列

**涉及其余文件**: `app/data_quality.py`, `data_quality` 表

**验收命令**:
```bash
curl /api/core-pool/readiness | jq '.distribution'
# EXPECTED: L2_ANALYZABLE=13, L2_ANALYZABLE_WITH_PB_MISSING=8
```

**回滚**: 移除 API endpoint, 删除 data_quality 表

---

## 阶段 2: 个股详情数据

**目标**: 核心池 21 只个股详情页展示快照+K线+估值

**修改范围**:
- 主项目 API: 新增 `GET /api/stocks/{market}/{code}/snapshot`, `/kline`, `/valuation`, `/data-quality`
- 主项目 DB: 新建 `snapshots`, `kline_daily`, `provider_stats` 表
- 前端: 个股详情页增加数据状态横幅 + 快照卡片 + K线图 + 估值卡片 + 缺失标注

**涉及文件**: `app/market_snapshot_router.py`, `app/kline_router.py`, `app/normalizer.py`, `app/providers/direct_http.py`, `app/providers/tencent_kline.py`

**验收命令**:
```bash
curl /api/stocks/A/600519/snapshot | jq '.pe_ratio'  # EXPECTED: ~18
curl /api/stocks/HK/00700/snapshot | jq '.pb_ratio'   # EXPECTED: null
curl /api/stocks/A/600519/kline?limit=5 | jq '.bars'   # EXPECTED: 161
```

**回滚**: 移除新增 API endpoints, 删除新增表

---

## 阶段 3: 非AI数据摘要报告

**目标**: 个股报告页生成 Markdown 数据摘要

**修改范围**:
- 主项目 API: 新增 `GET /api/reports/{market}/{code}/data-summary`
- 前端: 报告页增加 "数据摘要" tab, 不增加 "AI研报" tab

**涉及文件**: `app/report_builder.py` (非AI部分)

**验收命令**:
```bash
curl /api/reports/A/600519/data-summary | head -20
# EXPECTED: 包含 # 数据摘要 / PE/PB/市值 / 数据来源 / 非投资建议
```

**回滚**: 移除 report endpoint
