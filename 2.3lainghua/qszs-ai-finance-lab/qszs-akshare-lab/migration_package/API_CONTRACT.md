# API 合同 (主项目接入规范)

## 通用规则

- 所有响应包含 `source`, `provider_used`, `fetched_at`, `confidence_level`
- 以下 JSON 示例中的数值为**示意值** (基于 2026-07-07 某次快照)，实际返回的数值会随行情变化
- 禁止返回: `buy`, `sell`, `target_price`, `position_size`, `ai_conclusion`, `financial_analysis`
- 港股 PB 缺失时返回 `pb_ratio: null, pb_reason: "NOT_SUPPORTED_BY_PROVIDER"`
- readiness 须区分 `L2_ANALYZABLE` / `L2_ANALYZABLE_WITH_PB_MISSING`

---

## GET /api/core-pool/readiness

**用途**: 返回核心池 21 只 readiness 分布

**响应**:
```json
{
  "total": 21,
  "distribution": {
    "L2_ANALYZABLE": 13,
    "L2_ANALYZABLE_WITH_PB_MISSING": 8,
    "NOT_READY": 0
  },
  "stocks": [
    {"code": "600519", "market": "A", "readiness": "L2_ANALYZABLE", "snapshot_status": "READY", "kline_status": "READY"},
    {"code": "00700", "market": "HK", "readiness": "L2_ANALYZABLE_WITH_PB_MISSING", "snapshot_status": "READY", "kline_status": "READY"}
  ]
}
```

---

## GET /api/stocks/{market}/{code}/snapshot

**用途**: 单只股票快照行情

**响应 (A股 600519)**:
```json
{
  "code": "600519", "market": "A", "name": "贵州茅台",
  "price": 1194.92, "change_pct": -1.14,
  "volume": 11743, "amount": 1402970415.0,
  "pe_ratio": 18.06, "pb_ratio": 6.41,
  "total_market_cap": 1493700000000.0, "float_market_cap": 1493700000000.0,
  "provider_used": "tencent_direct", "field_confidence": "HIGH",
  "fetched_at": "2026-07-07T11:44:00Z",
  "unit_note": "市值/成交额=CNY, PE/PB=倍数(INFERRED)"
}
```

**响应 (港股 00700)**:
```json
{
  "code": "00700", "market": "HK", "name": "腾讯控股",
  "price": 469.40, "change_pct": 4.78,
  "pe_ratio": 17.14, "pb_ratio": null,
  "pb_reason": "NOT_SUPPORTED_BY_PROVIDER",
  "total_market_cap": 4267960000000.0,
  "provider_used": "tencent_hk_spot", "field_confidence": "HIGH",
  "fetched_at": "2026-07-07T11:44:00Z"
}
```

**降级规则**: price=NULL → 返回 404 + `{"error": "SNAPSHOT_NOT_AVAILABLE", "readiness": "NOT_READY"}`

---

## GET /api/stocks/{market}/{code}/kline

**用途**: 日K线数据

**参数**: `?limit=120&adjust=qfq`

**响应**:
```json
{
  "code": "600519", "market": "A",
  "adjust": "qfq",
  "provider_used": "tencent_a_kline",
  "bars": 161,
  "latest_trade_date": "2026-07-07",
  "data": [
    {"trade_date": "2026-07-07", "open": 1200.0, "high": 1202.0, "low": 1190.06, "close": 1195.34, "volume": 9197}
  ]
}
```

**降级规则**: bars<60 → readiness=PARTIAL; bars=0 → 404

---

## GET /api/stocks/{market}/{code}/valuation

**用途**: 估值字段

**响应**:
```json
{
  "code": "600519", "market": "A",
  "pe_ratio": 18.06, "pb_ratio": 6.41,
  "total_market_cap": 1493700000000.0, "total_market_cap_yi": 14937.0,
  "missing_fields": [],
  "readiness": "L2_ANALYZABLE"
}
```

**港股 PB 缺失**: `"pb_ratio": null, "pb_reason": "NOT_SUPPORTED_BY_PROVIDER"`

---

## GET /api/stocks/{market}/{code}/data-quality

**用途**: 数据质量状态

**响应**:
```json
{
  "code": "600519", "market": "A",
  "readiness_level": "L2_ANALYZABLE",
  "snapshot_status": "READY", "kline_status": "READY",
  "missing_fields": [],
  "kline_rows": 161, "latest_trade_date": "2026-07-07",
  "provider_used": "tencent_direct",
  "checked_at": "2026-07-07T11:45:00Z"
}
```

---

## GET /api/provider-stats

**用途**: Provider 健康状态

**响应**:
```json
{
  "providers": [
    {"name": "tencent_a_kline", "market": "A", "type": "kline_daily", "success": 13, "failure": 0, "avg_latency_ms": 7034},
    {"name": "tencent_hk_kline", "market": "HK", "type": "kline_daily", "success": 8, "failure": 0, "avg_latency_ms": 7341}
  ]
}
```

---

## GET /api/reports/{market}/{code}/data-summary

**用途**: 非AI Markdown 数据摘要

**响应**: `Content-Type: text/markdown`

禁止包含: AI观点, 财务分析, 买卖建议, 目标价, 港股PB判断。
