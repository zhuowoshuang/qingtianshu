# 清数智算 K 线模块重构前只读审计报告

> 审计日期：2026-07-07 | 模式：只读 | 未修改任何代码
> Git commit：3fd72ef | Git 前后一致：是

---

## 0. 本轮只读说明

- ✅ 只读，未修改任何文件
- ✅ Git 前后一致（仅新增本报告文件）
- ✅ 未执行 `npm build`（此前已验证通过）
- ✅ 请求了真实 API 6 次
- ✅ 查询了数据库
- ❌ 未修改数据库
- ❌ 未新增依赖

---

## 1. 关键版本

| 依赖 | 版本 |
|---|---|
| lightweight-charts | **5.2.0** |
| Next.js | 14.2.5 |
| React | 18.3.1 |
| TypeScript | ^5 |

---

## 2. K 线组件结构与职责

### 真实组件树

```
/stocks/[symbol]/page.tsx (client component, 368行)
│
├── TopSearch  (搜索栏)
├── DataStatusBanner  (数据状态横幅)
├── GlassCard (股票 header: 名称/代码/价格/来源)
├── StockQuoteMetricsCard  (行情指标卡片：11个指标)
│
├── GlassCard title="K 线走势"  ← K线容器
│   ├── <span> 数据来源标签
│   ├── <button> "放大查看"
│   └── TradingViewKlineChart  ← 核心图表组件
│       ├── KlineToolbar  (周期/主图/副图/放大 按钮)
│       │   ├── 周期：年线/月线/周线/日线
│       │   ├── 主图：MA / BOLL
│       │   ├── 副图：成交量 / MACD / KDJ
│       │   └── 放大按钮
│       ├── KlineTooltip  (悬浮数据行)
│       ├── 黄色提示条 (指标不足)
│       ├── <div ref={containerRef}>  ← lightweight-charts 实例挂载点
│       └── 底部图例 (legend)
│
├── GlassCard title="AI 研究观察"  (AI分析状态)
└── KlineFullscreenModal  (放大弹窗)
    └── TradingViewKlineChart (复用同一组件，hideFullscreenButton=true)
```

### 组件职责明细

| 组件/文件 | 职责 | 是否核心依赖 | 下一轮是否修改 |
|---|---|---|---|
| `TradingViewKlineChart.tsx` (843行) | 图表实例创建、series管理、工具栏、tooltip、响应式 | ✅ 核心 | **P0 必须重写** |
| `KlineFullscreenModal.tsx` | 放大弹窗包装，复用 TradingViewKlineChart | ✅ | P1 布局调整 |
| `stocks/[symbol]/page.tsx` | 数据获取、状态协调、模块组合 | ✅ | P1 减少耦合 |
| `StockQuoteMetricsCard.tsx` (201行) | 11指标卡片网格 | 否 | P2 可保留 |
| `technicalIndicators.ts` | MA/BOLL/MACD/KDJ 计算 + normalizeKlines | ✅ | P0 逻辑保留，增加成交量MA |
| `klineAggregation.ts` (73行) | 日→周/月/年聚合 | ✅ | P0 保留 |
| `formatters.ts` | formatPrice/Volume等 | 否 | 无需修改 |
| `freeStockApi.ts` | API调用 | 否 | 无需修改 |
| `types/freeStock.ts` | KlineBar等类型 | 否 | 可能需微调 |

---

## 3. 图表库 pane 能力审计

### lightweight-charts v5.2.0 的 pane 支持

**结论：完全支持多窗格架构。**

关键 API：

| API | 说明 |
|---|---|
| `chart.panes()` | 获取所有窗格 |
| `chart.addSeries(def, opts, paneIndex)` | 添加 series 到指定窗格 |
| `createChart({ addDefaultPane: false })` | 创建空图表，手动管理窗格 |
| `IPaneApi` | 窗格接口 |
| `priceScaleId` | 每 series 可绑定价位轴 |

### 三种方案对比评分

| 维度 | 方案A：单chart+多pane | 方案B：3个chart同步 | 方案C：当前overlay修补 |
|---|---|---|---|
| 实现复杂度 | ⭐⭐⭐ 中等 | ⭐⭐⭐⭐ 高 | ⭐ 低 |
| 与当前代码兼容 | ⭐⭐⭐ 可复用60% | ⭐⭐ 需大量重写 | ⭐⭐⭐⭐⭐ 几乎不变 |
| 视觉接近目标图 | ⭐⭐⭐⭐⭐ **最像券商终端** | ⭐⭐⭐⭐ 接近 | ⭐⭐ 差距大 |
| 响应式风险 | ⭐⭐⭐ 低 | ⭐⭐ 中等(3chart同步) | ⭐⭐⭐⭐⭐ 低 |
| 生命周期风险 | ⭐⭐⭐⭐ 低(单实例) | ⭐⭐ 中等(3实例协调) | ⭐⭐⭐⭐ 低 |
| 性能风险 | ⭐⭐⭐⭐ 低 | ⭐⭐⭐ 中等 | ⭐⭐⭐⭐ 低 |
| 可维护性 | ⭐⭐⭐⭐⭐ 高(官方推荐) | ⭐⭐ 低(自建同步) | ⭐⭐⭐ 中等 |
| 是否适合下一轮 | ✅ **推荐** | ❌ 过度工程 | ❌ 不满足目标 |

### **推荐：方案A — 单chart + 多pane**

**理由**：
1. lightweight-charts v5.2 原生支持 `chart.addSeries(..., paneIndex)` 和 `addDefaultPane`
2. 统一时间轴天然同步，无需手动协调3个chart的滚动/缩放
3. 十字光标自动跨pane联动
4. 是官方推荐的多窗格实现方式
5. 当前代码中 `priceScaleId: "sub"` 的 overlay 模式只需改为独立 pane

---

## 4. 当前 series 架构审计

### 4.1 所有 series 清单

| series | 类型 | 所属pane | priceScaleId | 颜色 | 默认显示 | 销毁重建 |
|---|---|---|---|---|---|---|
| 蜡烛图 | CandlestickSeries | 主图(default) | right | 红涨(#ef4444)/青跌(#22c55e) | ✅ | 是(每次切换周期) |
| MA5 | LineSeries | 主图 | default | #3b82f6(蓝) | overlay=ma | 是 |
| MA10 | LineSeries | 主图 | default | #f97316(橙) | overlay=ma | 是 |
| MA60 | LineSeries | 主图 | default | #a855f7(紫) | overlay=ma | 是 |
| MA120 | LineSeries | 主图 | default | #06b6d4(青) | overlay=ma | 是 |
| BOLL上轨 | LineSeries(dotted) | 主图 | default | #d8b4fe(浅紫) | overlay=boll | 是 |
| BOLL中轨 | LineSeries(dashed) | 主图 | default | #94a3b8(灰蓝) | overlay=boll | 是 |
| BOLL下轨 | LineSeries(dotted) | 主图 | default | #d8b4fe(浅紫) | overlay=boll | 是 |
| 成交量柱 | HistogramSeries | 主图(overlay) | **sub** | rgba(红/青,0.25) | subChart=volume | 是 |
| MACD柱 | HistogramSeries | 主图(overlay) | **sub** | rgba(红/青,0.45) | subChart=macd | 是 |
| DIF | LineSeries | 主图(overlay) | **sub** | #3b82f6(蓝) | subChart=macd | 是 |
| DEA | LineSeries | 主图(overlay) | **sub** | #f97316(橙) | subChart=macd | 是 |
| K | LineSeries | 主图(overlay) | **sub** | #3b82f6(蓝) | subChart=kdj | 是 |
| D | LineSeries | 主图(overlay) | **sub** | #f97316(橙) | subChart=kdj | 是 |
| J | LineSeries | 主图(overlay) | **sub** | #a855f7(紫) | subChart=kdj | 是 |
| 最高/最低marker | SeriesMarkers | 主图 | — | 红/青箭头 | ✅ | 是 |

### 4.2 关键问题诊断

**1. 成交量为什么"像贴在主图底部"？**
```
rightPriceScale.scaleMargins: { top: 0.05, bottom: 0.28 }
priceScale("sub").scaleMargins: { top: 0.82, bottom: 0 }
```
成交量用的是 `priceScaleId: "sub"` + `scaleMargins.top: 0.82`。这**不是独立窗格**，而是将副图 series 挤在主图底部的 18% 区域内。视觉上像主图的一部分，不像独立窗格。

**2. MACD 能否和成交量同时显示？**
不能。`subChart` 是单选状态（volume/macd/kdj 三选一）。因为 overlay 模式只有一个 "sub" priceScale，无法同时容纳两个不同的指标。

**3. BOLL 为什么观感过重？**
三根线(上/中/下轨)和 4 根 MA 线都叠在主图上，总共 3-7 条叠加线。颜色虽然调淡了但仍显杂乱。

**4. 副图切换是否重建整个图表？**
是。`useEffect` 依赖 `[periodData, height, overlay, subChart]`，任一变化都会 `chart.remove()` 后重建。每次切换副图/主图指标/周期都会销毁全部series并重建。

**5. scale 冲突？**
当前主图蜡烛和副图(volume/MACD/KDJ)混在同一个 chart 实例，共享 timeScale 但分不同的 priceScale("sub")。架构上不是 pane 而是 scale overlay。

**6. Tooltip 字段？**
展示：日期、开/高/低/收、涨跌、量、MA5/10/60/120(或BOLL三轨)、DIF/DEA/MACD(或K/D/J)。
缺失：**成交额(amount)、换手率(turnoverRate)、振幅(amplitude)**。

**7. 成交量 MA5/MA10？**
❌ 不存在。当前成交量只是红/青柱状图，无均量线。

**8. MACD 公式口径？**
前端 `calculateMACD()` 使用的是标准 EMA(12,26,9) 公式，与国内终端一致(默认参数)。

---

## 5. 当前页面几何与布局

### 关键测量（560px图表高度，600519为例）

| 区域 | 真实占用 |
|---|---|
| 图表卡片宽度 | ~1260px (1280px视口下) |
| 卡片padding | 0 (overflow-hidden) |
| 工具栏高度 | ~40px (px-4 py-2) |
| Tooltip高度 | ~30px |
| 主图绘图区 | ~430px (height=560 - 工具栏40 - tooltip30 - legend30 - 提示条等) |
| 成交量区域 | ~55px (scaleMargins.top=0.82 → 18% of 430px) |
| MACD区域 | 同上(~55px) |
| 底部图例 | ~35px |
| 时间轴 | ~25px |
| 右侧价格轴 | ~65px |
| 默认可视K线数 | **~60根** (line 451: `visibleStart: total - 60`) |

### 为什么主图显得"空、稀、松"？

1. **height=560px 太高**：60根蜡烛散布在430px绘图区，每根约7.2px间距，视觉稀疏
2. **barSpacing 自动计算**：lightweight-charts 根据 width/(visible candles) 自动分配，60根×1260px→每根~21px，远大于券商终端的6-10px
3. **`fitContent()` + `setVisibleLogicalRange` 先全量再缩回**：首次全量fitContent后又强制缩到60根，过程闪烁
4. **card padding 为0但外层有 gap-6**：`space-y-6` 给每个卡片24px间距
5. **K线卡片上方的 StockQuoteMetricsCard 占用约200px**：11个指标+行业概念，不必要的纵向空间

### 与目标图最大的布局差异

| 差异点 | 当前 | 目标图(券商终端) |
|---|---|---|
| 主图高度占比 | ~55% | ~60% |
| 成交量独立窗格 | ❌ 贴底18% | ✅ 独立窗格~15% |
| MACD独立窗格 | ❌ 与成交量互斥 | ✅ 独立窗格~15% |
| 同屏K线数 | ~60根(稀疏) | ~100-120根(密集) |
| 背景色 | 白色 #ffffff | 黑色/深灰 |
| OHLC信息条 | 跨行tooltip | 顶部固定条 |
| 涨跌色 | 红涨青跌 ✅ | 红涨青跌 ✅ |
| 网格线 | 浅灰色 | 暗色细线 |
| 信息密度 | 低(留白多) | 高(紧凑) |

---

## 6. 真实数据能力

### API 返回数据

| 股票 | klines | price_history | earliest | latest | quote |
|---|---|---|---|---|---|
| 600519 | 166 | 166 | 2025-10-29 | 2026-07-06 | ✅ |
| 002415 | 166 | 166 | 2025-10-29 | 2026-07-06 | ✅ |
| 603173 | 142 | 142 | 2025-12-01 | 2026-07-06 | ✅ |
| 300866 | 142 | 142 | 2025-12-01 | 2026-07-06 | ✅ |
| 000776 | 166 | 166 | 2025-10-29 | 2026-07-06 | ✅ |
| 688981 | 142 | 142 | 2025-12-01 | 2026-07-07 | ✅ |

**结论**：
- 所有6只股票均有 **142-166 根日K线**，覆盖约6-8个月
- `klines` 和 `price_history` 是**同一数据**（长度相同，duplicate）
- **数据足够**支撑 MA120(需120根)、BOLL(20根)、MACD(26根)、KDJ(9根)
- 为什么页面上只显示60根？代码写死了 `setVisibleLogicalRange({ from: total-60, to: total-1 })`

---

## 7. 周期能力诚实性

| 周期 | 真实数据 | 可日线聚合 | 前端支持 | 下一轮显示 | 文案 |
|---|---|---|---|---|---|
| 日线 | ✅ daily_prices | — | ✅ | ✅ 显示 | "日线" |
| 周线 | ❌ 无独立表 | ✅ aggregateToWeekly | ✅ | ✅ 显示 | "周线" |
| 月线 | ❌ 无独立表 | ✅ aggregateToMonthly | ✅ | ✅ 显示 | "月线" |
| 年线 | ❌ 无独立表 | ✅ aggregateToYearly | ✅ | ⚠️ 灰显(<2根时) | "年线" |
| 分时 | ❌ | ❌ | ❌ | ❌ 隐藏 | — |
| 1分钟 | ❌ | ❌ | ❌ | ❌ 隐藏 | — |
| 5分钟 | ❌ | ❌ | ❌ | ❌ 隐藏 | — |
| 15分钟 | ❌ | ❌ | ❌ | ❌ 隐藏 | — |
| 30分钟 | ❌ | ❌ | ❌ | ❌ 隐藏 | — |
| 60分钟 | ❌ | ❌ | ❌ | ❌ 隐藏 | — |

**第一阶段建议保留按钮**：日线(默认)、周线、月线。年线仅在>=2根时显示。分钟级/分时全部禁止。

---

## 8. 15个关键问题逐条回答

1. **当前 K 线组件有几个图表实例？** 1个 (chartRef.current 单例)

2. **成交量是否独立窗格？** 否。用 priceScaleId "sub" + scaleMargins.top:0.82 伪造成"底部区域"

3. **MACD 能否和成交量同屏？** 不能。subChart 单选，受限于单 scale overlay

4. **BOLL/MACD/KDJ 显示逻辑？** overlay 控制主图叠加(MA/BOLL二选一)，subChart 控制副图指标(volume/macd/kdj三选一)，每次切换全部销毁重建

5. **当前默认同屏K线数？** ~60根（代码写死）

6. **目标图同屏K线数？** ~100-120根（券商终端典型密度）

7. **为什么"臃肿而不专业"？** 白色背景+大padding+60根稀疏蜡烛+单pane overlay伪装+非独立成交量窗格+StockQuoteMetricsCard额外占用200px

8. **当前版本是否支持 pane？** ✅ lightweight-charts v5.2 完全支持多pane（`addDefaultPane`, `chart.panes()`, `paneIndex` 参数）

9. **推荐方案？** **方案A：单chart+多pane**（统一时间轴，官方推荐，维护成本最低）

10. **数据是否足够 MA120/BOLL/MACD/周月年？** ✅ 142-166根日线，足够所有指标。周月年通过前端聚合即可

11. **应该显示哪些周期？** 日线(默认)、周线、月线。年线有条件显示。分钟级全禁

12. **tooltip/图例缺什么？** 成交额(amount)、换手率(turnoverRate)、成交量MA5/MA10

13. **成交量MA5/MA10？** 不存在。补法：前端新增 volMA5/volMA10 LineSeries，最简单的低风险新增

14. **当前与目标图最大5个差距：**
    - ① 单pane overlay伪装 vs 三pane独立窗格
    - ② 白底 vs 黑底
    - ③ 60根稀疏蜡烛 vs 100+根密集蜡烛
    - ④ 主图+副图互斥 vs 主+量+MACD同屏
    - ⑤ OHLC信息在浮动tooltip vs 顶部固定信息条

15. **最小但真正有效的改造路径：**
    - Step 1: 单chart→三pane(主图+成交量+MACD)，黑底主题
    - Step 2: 默认显示100根蜡烛
    - Step 3: 顶部固定OHLC信息条 + 成交量MA5/MA10
    - Step 4: 保留MA/BOLL切换、周期切换、KDJ能力
    - **不动：** API、StockQuoteMetricsCard、页面其他模块

---

## 9. 下一轮改造文件清单

| 文件 | 当前问题 | 改什么 | P0 | 只改布局 | 需改逻辑 | 风险 |
|---|---|---|---|---|---|---|
| **TradingViewKlineChart.tsx** | overlay伪装pane、重建所有series、白底、60根限制 | 重写：三pane架构、黑底主题、100根默认、不全量重建 | ✅ P0 | 否 | 是(核心) | 中 |
| **KlineFullscreenModal.tsx** | 弹窗复用KlineChart，当前OK | 调整弹窗尺寸配合新三pane布局 | ✅ P1 | 是 | 否 | 低 |
| stocks/[symbol]/page.tsx | K线区域拿到data后不做转换 | 减少K线耦合，移除重复的normalizeKlines调用 | P2 | 否 | 否 | 低 |
| **technicalIndicators.ts** | 缺少volumeMA计算 | 新增 calculateVolumeMA(bars, period) | ✅ P1 | 否 | 是 | 低 |
| klineAggregation.ts | 当前正常 | 保留，无需修改 | ❌ | — | — | — |
| formatters.ts | 当前正常 | 保留，无需修改 | ❌ | — | — | — |
| types/freeStock.ts | KlineBar字段OK | 可能需加 volumeMA 相关类型 | P2 | 否 | 否 | 低 |
| globals.css | 无暗色主题变量 | 新增 .kline-dark 相关 CSS 变量 | P2 | 是 | 否 | 低 |

---

## 10. 最终结论

**PASS — 审计充分，已可进入下一轮正式改造。**

- 图表库版本 v5.2.0 完全支持多pane架构
- 真实数据142-166根日线/只，足够支持所有指标
- 周/月/年线可通过日线前端聚合
- 不需要任何后端改动
- 下一轮改造边界：仅 TradingViewKlineChart.tsx（重写）+ technicalIndicators.ts（新增volMA）+ KlineFullscreenModal.tsx（调整尺寸）
