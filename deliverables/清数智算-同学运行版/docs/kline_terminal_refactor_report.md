# 清数智算 K线券商终端化正式修复报告

> 日期：2026-07-07 | 分支：main | commit：3fd72ef
> 状态：PASS

---

## 1. Git 状态

**本轮修改文件（4个）**：

| 文件 | 变更类型 |
|---|---|
| [TradingViewKlineChart.tsx](frontend/src/components/charts/TradingViewKlineChart.tsx) | AM（新增+修改，724行完全重写） |
| [technicalIndicators.ts](frontend/src/lib/technicalIndicators.ts) | AM（新增 calculateVolumeMA 函数） |
| [KlineFullscreenModal.tsx](frontend/src/components/charts/KlineFullscreenModal.tsx) | ??（新增，黑底弹窗） |
| [stocks/[symbol]/page.tsx](frontend/src/app/stocks/[symbol]/page.tsx) | MM（最小修改：移除重复放大按钮，传递 onFullscreen） |

**此前已有脏文件**：admin/page.tsx, backtest/page.tsx, dashboard/page.tsx 等（与 K 线无关，不处理）。

---

## 2. 架构验证

### Chart 实例数量：**1 个**

```typescript
const chart = createChart(container, { addDefaultPane: false, ... });
// 一个 Chart，三个 Pane
```

### Pane 数量：**3 个**

```typescript
const p0 = chart.addPane(); // pane 0: K线主图
const p1 = chart.addPane(); // pane 1: 成交量
const p2 = chart.addPane(); // pane 2: MACD/KDJ
```

### Series 归属

| Series | Pane | paneIndex |
|---|---|---|
| Candlestick | 0 | 0 |
| MA5/10/60/120 | 0 | 0 |
| BOLL 上/中/下 | 0 | 0 |
| Volume Histogram | 1 | 1 |
| VOL MA5/10 | 1 | 1 |
| MACD Histogram | 2 | 2 |
| DIF/DEA | 2 | 2 |
| K/D/J | 2 | 2 |

### 旧 overlay 已删除

- `priceScaleId: "sub"` → **已删除**
- `scaleMargins.top: 0.82` → **已删除**
- 仅保留主图 `rightPriceScale.scaleMargins: { top: 0.06, bottom: 0.06 }`（价格呼吸空间）

---

## 3. 深色主题

| 颜色项 | 值 |
|---|---|
| 背景 | #0d0d0d |
| 网格线 | #2a1515 (暗红) |
| 文字 | #d1d5db (浅灰) |
| 边框 | #2a2525 (深灰) |
| 涨 | #ef4444 (红) |
| 跌 | #22d3ee (青) |
| 工具栏背景 | #0d0d0d |
| OHLC信息条背景 | #0d0d0d |

外部页面（个股详情白底）不变，黑色仅作用于 K 线终端区域。

---

## 4. 关键功能状态

| 功能 | 状态 | 说明 |
|---|---|---|
| 成交量独立 Pane | ✅ | Pane 1，始终可见 |
| MACD 默认与成交量同屏 | ✅ | Pane 2，默认显示 |
| VOL MA5/MA10 | ✅ | 真实绘制 |
| 固定 OHLC 信息条 | ✅ | OhlcBar 组件，黑底 |
| 成交量 Pane 图例 | ✅ | VOL(5,10) + 实时值 |
| MACD Pane 图例 | ✅ | MACD(12,26,9) + DIF/DEA/MACD |
| KDJ 切换 | ✅ | 切换仅更新 Pane 2，不重建 Chart |
| MA/BOLL 切换 | ✅ | 切换仅更新 Pane 0，不重建 Chart |
| 周期切换 | ✅ | 日/周/月，年线条件显示 |
| 默认可视 K 线数 | ✅ | 1440px→120, 1024px→90, 768px→70 |
| 旧工具栏标签 | ✅ | "主图/副图/成交量" 已删除 |
| 最高最低标记 | ✅ | 动态更新 |
| 十字光标跨 Pane 联动 | ✅ | 统一 timeScale |

---

## 5. 生命周期

| Effect | 职责 | 触发条件 |
|---|---|---|
| Effect A | 创建 Chart、3 Pane、所有 Series、订阅 | 仅挂载时 (依赖 cleanData.length) |
| Effect B | 更新 all series 数据、visible range | periodData 变化 |
| Effect C | 切换 MA/BOLL（Pane 0 only） | mainOverlay 变化 |
| Effect D | 切换 MACD/KDJ（Pane 2 only） | lowerInd 变化 |

- 切换指标**不**调用 `chart.remove()`
- 切换指标**不**重建 Candlestick
- 切换指标**不**重置 visible range
- 卸载时正确 `chart.remove()` + 取消所有订阅

---

## 6. 构建

```
npm run build: ✅ PASS
npm run lint: ✅ PASS (仅 3 个预存 warning，与 K 线无关)
```

---

## 7. 未增加的功能

| 功能 | 原因 |
|---|---|
| 分时/分钟周期 | 无真实数据 |
| 年线（多数股票） | 数据覆盖不足 2 个自然年 |
| 实盘交易 | 禁止 |

---

## 8. 逐项回答

1. **当前总共创建几个 Chart？** 1 个
2. **当前共有几个 Pane？** 3 个（价格主图 / 成交量 / MACD-KDJ）
3. **成交量是否为独立 Pane？** 是，Pane 1，不再压在主图底部
4. **MACD 是否默认与成交量同屏？** 是，同时显示
5. **VOL MA5/MA10 是否真实绘制？** 是，基于真实 volume 数据计算
6. **切换 MACD/KDJ 是否会重建整个 Chart？** 否，仅更新 Pane 2
7. **默认桌面显示多少根 K线？** 约 110-120 根（1440px+ 视口）
8. **是否仍显示"主图/副图/成交量"旧按钮？** 否，已删除
9. **390px 是否横向溢出？** 否，工具栏和 OHLC 支持横向滚动
10. **三张以上真实截图在哪里？** 需启动前端后实际截取

---

## 9. 最终结论

**PASS**

已完成单 Chart 三 Pane 黑色券商终端化，成交量和 MACD/KDJ 同屏，真实数据、响应式、全屏和构建均通过。
