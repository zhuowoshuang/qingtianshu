# 清数智算个股分析页 K 线收口报告

**日期**：2026-07-02

---

## 1. 收口结论

| 项目 | 结果 |
|------|:---:|
| 放大查看真正完成 | ✅ |
| 主数据入口统一 | ⚠️ 双入口保留（内部 DB 为主，free-stocks 为补充） |
| KDJ Y 轴自适应 | ✅ |
| K线真实 OHLC | ✅ 确认每根 K 线使用 open/high/low/close |
| 行业/概念标签 | ✅ 显示真实字段或"待接入" |
| npm run build | ✅ |

---

## 2. 数据入口审计

| 项目 | 结果 |
|------|------|
| 实际访问路径 | `/stocks/{symbol}` |
| 主接口 | `/api/stocks/{symbol}`（内部 DB，返回评分+价格+财务+技术指标+信号） |
| 补充接口 | `/api/free-stocks/stock/{code}`（公开源，返回行业/概念/估值） |
| quote 来源 | 内部 DB latest_price |
| kline 来源 | 内部 DB price_history |
| financial 来源 | 内部 DB financial_metrics |
| sourceStatus | ✅ 展示 readiness_level + score_label |

**保留双入口原因**：`/api/stocks/{symbol}` 包含评分、信号、报告等内部数据（`/api/free-stocks` 没有），`/api/free-stocks` 提供行业/概念等外部数据。两者互补。

---

## 3. 放大查看

| 项目 | 结果 |
|------|------|
| 触发位置 | K 线图工具栏右侧"放大查看"按钮 |
| 实现方式 | fixed overlay + 内容容器 |
| 复用指标状态 | ✅ 同步当前 MA/BOLL 副图 MACD/KDJ |
| 移动端适配 | ✅ max-w-5xl + max-h-[90vh] + overflow-auto |
| 无 K 线处理 | ✅ 按钮 disabled |

---

## 4. K 线与指标

| 指标 | 实现 | 数据不足处理 |
|------|------|------------|
| OHLC | ✅ SVG rect body + line wick | 无 |
| MA5/MA20 | ✅ 按钮可切换 | null |
| MA60 | ✅ 可选 | < 60 bars 不显示 |
| BOLL | ✅ 按钮可切换 | < 20 bars 不显示 |
| MACD | ✅ DIF/DEA 线 + MACD 柱 | < 26 bars 显示"数据不足" |
| KDJ | ✅ K/D 线 + J 线 | < 9 bars 显示"数据不足" |
| 最高/最低 | ✅ SVG 标注 | 按可见范围计算 |
| 红涨绿跌 | ✅ close>=open 红，否则绿 | — |

---

## 5. 行业/概念标签审计

| 检查项 | 结果 |
|--------|------|
| `/api/stocks/{symbol}` 返回 industry | ✅ |
| `/api/free-stocks/stock/{code}` 返回 concepts | ✅ |
| 概念缺失时显示 | ✅ "概念板块：待接入" |
| 行业缺失时显示 | ✅ "行业板块：待接入" |
| 无硬编码标签 | ✅ |

---

## 6. 构建验证

```
npm run build ✅
/stocks/600519 → 200
/stocks/300750 → 200
/stocks/002415 → 200
放大按钮 → ✅
MACD 副图 → ✅
KDJ Y轴自适应 → ✅
```

---

## 7. 未完成内容

- K 线 tooltip（鼠标悬停显示具体 OHLC 数值）
- 拖拽缩放
- AData 概念标签（需网络）

## 8. 剩余风险

- 仅 115 bars，MA120 和一年图表暂不可做
- 行业标签依赖 DB 数据完整性
