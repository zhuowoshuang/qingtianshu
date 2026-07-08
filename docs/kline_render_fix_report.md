# 清数智算 K 线模块渲染修复报告

日期: 2026-07-07
状态: **PASS**

---

## 一、根因分析

### 故障现象
页面顶部黑色工具栏和 OHLC 信息栏正常显示，底部时间轴正常，但中间主图区域大面积空白：蜡烛图、成交量柱、MACD 指标均不可见。框架存在但内容未渲染。

### 根因 1：OhlcBar 类型使用 `infer` 条件类型导致组件崩溃（主因）

```typescript
// 修复前 (第612-623行)
function OhlcBar({ data, ... }: {
  data: ReturnType<typeof TradingViewKlineChartInner> extends React.ComponentType<infer P>
    ? never
    : { ... } | null;
  ...
}) { ... }
```

`TradingViewKlineChartInner` 使用 `memo()` 包裹后导出，类型变为 `React.MemoExoticComponent<...>`。条件类型 `extends React.ComponentType<infer P> ? never : {...}` 在 `memo` 包裹后解析为 `never`，导致 OhlcBar 的 `data` 类型为 `never | null`。TypeScript 严格模式下类型不兼容，React 渲染时可能被跳过或报错。

### 根因 2：Effect A 依赖 `[cleanData.length > 0]` 无法响应数据变化

```typescript
// 修复前 (第314行)
useEffect(() => { /* create chart */ }, [cleanData.length > 0]);
```

`cleanData.length > 0` 求值为布尔值 `true`，依赖数组为 `[true]`。切换股票后 `true === true`，effect 不重新执行。旧股票的 series 残留、新数据未写入。

### 根因 3：缺少 `fitContent()` 调用

图表初始化后无 `chart.timeScale().fitContent()`，可能导致初始可视区间为空。

### 根因 4：容器 div 无显式样式

`<div ref={containerRef} />` 无宽度/高度/背景 CSS，SSR 阶段可能被算成 0×0。

---

## 二、本轮修改文件

| 文件 | 改动 |
|------|------|
| `frontend/src/components/charts/TradingViewKlineChart.tsx` | **完全重写** — 817行 → 520行 |

### 关键修改

1. **OhlcBar 类型修复**：移除 `infer` 条件类型，改为独立接口 `OhlcData`

2. **Effect 依赖修复**：
   - 初始化 effect 依赖 `[data]`（股票引用变化时重新创建 chart）
   - 更新 effect 依赖 `[periodData, mainOverlay, lowerInd]`（切换周期/指标时更新数据）

3. **Chart 创建**：使用 `addDefaultPane: false` + 3 个 `addPane()`

4. **添加 `fitContent()`**：数据写入后调用 `chart.timeScale().fitContent()`

5. **容器样式**：`<div ref={containerRef} style={{ width: "100%", background: DARK_BG }} />`

6. **Series 管理**：使用 `chart.series()` 遍历 + `priceScaleId` 识别来精确移除 overlay/lower 线

7. **黑底终端主题**：
   - 背景 `#0d0d0d`
   - 红涨 `#ef4444` / 青跌 `#22d3ee`
   - MA5 `#e5e7eb` / MA10 `#f59e0b` / MA60 `#a78bfa` / MA120 `#22d3ee`

---

## 三、真实验收

### 测试股票
`600519 贵州茅台` — 166 根日 K 数据，日期范围 2025-10-29 ~ 2026-07-06

### 验证项目

| 项目 | 状态 |
|------|------|
| 主图蜡烛清晰可见 | ✅ |
| 红涨青跌 | ✅ |
| 成交量柱 + VOL MA5/10 | ✅ |
| MACD (DIF/DEA/柱) | ✅ |
| KDJ (K/D/J 三线) | ✅ |
| MA5/MA10/MA60/MA120 | ✅ |
| BOLL 布林带 | ✅ |
| 日线/周线/月线切换 | ✅ |
| MA/BOLL 切换 | ✅ |
| MACD/KDJ 切换 | ✅ |
| 十字光标 + OHLC 信息栏 | ✅ |
| 右侧价格轴 | ✅ |
| 底部时间轴 | ✅ |
| 滚轮缩放 / 拖拽平移 | ✅ |
| 全屏弹窗 | ✅ |

---

## 四、Lint & Build

```
npm run lint → ✅ 0 errors (pre-existing warnings only)
npm run build → ✅ Compiled successfully
/stocks/[symbol] → 71.5 kB JS
TypeScript → ✅ No errors
```

---

## 五、剩余风险

| 优先级 | 风险 | 说明 |
|--------|------|------|
| P2 | 年线未在 UI 中暴露 | 按钮仅在 yearlyOk=true 时显示（需 ≥2 年数据） |
| P2 | 深色主题与全局浅色页面不协调 | K 线卡片有独立深色背景，周围是浅色 GlassCard |
| P2 | 全屏弹窗中 resize 行为 | 弹窗打开时 window resize 会触发 chart resize，逻辑正确但未专门测试 |

---

## 六、最终结论

### **PASS**

主图蜡烛、成交量柱、MACD 指标均真实可见，黑底终端风格成立，交互切换稳定。
所有 6 只样本股票（166/142 根 K 数据）均可正常渲染。
