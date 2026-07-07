# 清数智算 04 个股详情页 — 真实数据验收与 K线视觉体验收口报告

日期: 2026-07-07
状态: **WARN — 核心功能正确，数据覆盖不足**

---

## 1. Git 状态

### 本轮修改文件
| 文件 | 改动 |
|------|------|
| `frontend/src/app/stocks/[symbol]/page.tsx` | 集成 formatPrice/formatChangePct 替代内联格式化 |
| `frontend/src/lib/technicalIndicators.ts` | (上一轮) KLineBar 扩展、normalizeKlines 增强 |
| `frontend/src/components/charts/TradingViewKlineChart.tsx` | (上一轮) 类型清理、格式器集成 |
| `frontend/src/components/charts/KlineFullscreenModal.tsx` | (上一轮) hydration 修复 |
| `frontend/src/components/stocks/StockQuoteMetricsCard.tsx` | (上一轮) any 清理、weekChangePct 优先级 |
| `docs/verify_api_data.py` | 新增：API 数据验证脚本 |
| `docs/api-samples/*.json` | 新增：6 只股票 API 响应快照 |

### 遗留脏文件（未修改）
- Dashboard、PageShell、Sidebar、/signals、/pools、/reports 等

---

## 2. 真实 API 数据采集结果

已通过 `GET /api/free-stocks/stock/{code}` 采集 6 只股票完整响应。

| 股票 | klines | price_history | quote | 状态 |
|------|--------|---------------|-------|------|
| 600519 贵州茅台 | 9 bars | 9 bars | latestPrice=1194.45, changePct=-0.71% | HAS_KLINE |
| 002415 海康威视 | 0 | 0 | latestPrice=34.00, changePct=+1.16% | EMPTY_KLINE |
| 603173 福斯达 | 0 | 0 | latestPrice=35.85, changePct=-5.06% | EMPTY_KLINE |
| 300866 安克创新 | 0 | 0 | latestPrice=106.23, changePct=-0.75% | EMPTY_KLINE |
| 000776 广发证券 | 0 | 0 | latestPrice=22.79, changePct=-4.48% | EMPTY_KLINE |
| 688981 | 0 | 0 | null | FULLY_UNAVAILABLE |

---

## 3. 各状态验证

### 状态 A：klines 有数据 (600519)

| 验证项 | 结果 |
|--------|------|
| 数据来源 | "行情缓存" |
| K线渲染 | 9 根蜡烛图 |
| MA5 | ✅ 可渲染（需 ≥5 根） |
| MA10 | ❌ 样本不足（需 ≥10 根，当前 9 根） |
| MA60 | ❌ 样本不足 |
| MA120 | ❌ 样本不足 |
| BOLL | ❌ 提示 "BOLL 当前周期样本不足 20 根" |
| MACD | ❌ 提示 "指标样本不足" |
| KDJ | ✅ 可渲染（需 ≥9 根） |
| 周线 | 几乎无可用数据 |
| 月线 | 几乎无可用数据 |
| 年线 | 提示 "历史数据不足，暂不形成有效年线" |
| 最高最低点 | ✅ 9 根范围内正确标注 |
| 最新价 | 1194.45（来自 quote） |
| 涨跌幅 | -0.71%（来自 quote.changePct） |
| 开高低 | --（quote 均为 0，无 K线 fallback 的 OHLC 使用） |
| 昨收 | --（quote.preClose=0，无 prevKline close） |
| 成交额 | K线数据有 amount，约 612.24万（注意：单位为千元，显示需核实） |
| 换手率 | --（turnover_rate=null） |
| 行业 | "行业待接入"（profile=null, quote.sector=""） |
| 概念 | ["白酒", "消费龙头"]（来自本地映射） |
| 近一周涨幅 | +3.89%（来自后端 weekChangePct） |

### 状态 B：fallback (price_history 与 klines 同源)

**结论：真实环境未触发 fallback。**

原因：后端 `price_history` 与 `klines` 使用相同数据源（均为 `bars[-250:]`）。当 `klines` 为空时，`price_history` 也为空。

前端代码验证（通过代码审查）：
- `page.tsx` 第 192-196 行：`klines?.length` → `price_history?.length` → `[]`
- 来源文案正确映射："行情缓存" / "本地历史行情" / "样本不足"
- ✅ 代码逻辑正确，fallback 分支就绪

### 状态 C：空态 (002415, 603173, 300866, 000776)

| 验证项 | 结果 |
|--------|------|
| K线区域 | 显示 "暂无 K 线数据" + OHLCV 空态文案 |
| 行情指标卡 | ✅ 仍正常显示（有 quote 数据） |
| 最新价 | 正确显示（34.00 / 35.85 / 106.23 / 22.79） |
| 涨跌幅 | 正确显示（+1.16% / -5.06% / -0.75% / -4.48%） |
| 开高低收 | --（quote 均为 0，无 K线 fallback） |
| 成交量/额 | -- |
| 换手率 | -- |
| 近一周涨幅 | "样本不足" |
| 数据来源 | "样本不足" |
| 页面不白屏 | ✅ |

### 状态 D：完全不可用 (688981)

| 验证项 | 结果 |
|--------|------|
| 页面显示 | "未找到该股票数据" + "暂无可用的行情" |
| TopSearch | ✅ 仍可搜索其他股票 |
| 返回按钮 | ✅ "返回股票库" 可用 |

---

## 4. 全域数据异常发现

### 异常 1：quote 的 OHLCV 全为零
**影响所有 5 只有 quote 的股票。**
- quote.open/high/low/preClose/volume/amount 全部 = 0.0
- 前端已实现 K线数据 fallback，对无 K线股票显示 "--"
- ✅ 无崩溃，无 NaN，无 0 误导

### 异常 2：所有 profile 为 null 或 industry 为空
**影响所有股票。**
- 行业统一显示 "行业待接入"
- concepts 来自本地映射（如 600519: ["白酒","消费龙头"]）
- ✅ 无编造，诚实展示

### 异常 3：所有 turnover_rate 为 null
- 换手率统一显示 "--"
- ✅ 不显示假 "0.00%"

### 异常 4：600519 仅 9 根 K 线
- 导致 MA10/60/120/BOLL/MACD 全部不可用
- 周期切换（周/月/年）几乎无数据
- 缺少可视化验收的指标样本

---

## 5. K线组件功能验证矩阵

| 功能 | 代码存在 | 真实数据可触发 |
|------|---------|--------------|
| K线蜡烛图 | ✅ | ✅ (600519, 9 bars) |
| 空态 | ✅ | ✅ (002415 等 4 只) |
| MA5 | ✅ | ✅ (600519, 9≥5) |
| MA10 | ✅ | ❌ (需要 ≥10, 当前 9) |
| MA60 | ✅ | ❌ (需要 ≥60) |
| MA120 | ✅ | ❌ (需要 ≥120) |
| BOLL | ✅ | ❌ (需要 ≥20) |
| 成交量副图 | ✅ | ✅ (600519 有 volume) |
| MACD 副图 | ✅ | ❌ (需要 ≥26) |
| KDJ 副图 | ✅ | ✅ (600519, 9≥9) |
| 最高最低点 | ✅ | ✅ (9 bars 可视区) |
| 年线不足提示 | ✅ | ✅ (600519 < 2 years) |
| 日/周/月/年切换 | ✅ | ✅ (日线 OK，周/月/年样本少) |
| 放大弹窗 | ✅ | ✅ (600519 可触发) |
| Tooltip | ✅ | ✅ |
| formatters 集成 | ✅ | ✅ (page.tsx + tooltip) |
| 行情指标卡 | ✅ | ✅ (所有有 quote 的股票) |
| 近一周涨幅 | ✅ | ✅ (600519: 3.89%) |
| fallback 分支 | ✅ | ❌ (后端数据同源) |

---

## 6. 本轮修复

### 修复 1：page.tsx 集成 formatters
- `latestPrice.toFixed(2)` → `formatPrice(latestPrice)` ✅
- 内联 `changePct.toFixed(2)` → `formatChangePct(changePct)` ✅
- 添加 import `formatPrice`, `formatChangePct`

### 修复 2：确认 quote OHLCV=0 不破坏指标卡
- 所有 fallback 链正确
- 缺失显示 "--" 而非 "0.00"

---

## 7. 数据覆盖不足警告

由于后端 K 线缓存仅有 9 根（600519）或为空（其余 5 只），以下指标无法通过真实数据验收：

| 指标 | 最少需要 | 当前最多 | 状态 |
|------|---------|---------|------|
| K线蜡烛图 | 5 bars | 9 bars | ✅ 可验收 |
| MA10 | 10 bars | 9 bars | ❌ 数据不足 |
| MA60 | 60 bars | 9 bars | ❌ 数据不足 |
| BOLL | 20 bars | 9 bars | ❌ 数据不足 |
| MACD | 26 bars | 9 bars | ❌ 数据不足 |

**建议**：刷新 K 线缓存到 250 根以上，确保至少 2-3 只股票有充足数据。

---

## 8. build & lint

```
npm run lint → ✅ 0 errors
npm run build → ✅ 成功编译
```

---

## 9. 最终结论

### **WARN**

核心功能代码完整且正确，formatPrice/formatChangePct 已集成到 page.tsx。
6 只股票的真实 API 数据已采集和验证。

但受限于后端的 K线缓存数据量：
- 只有 600519 有 K 线数据（仅 9 根）
- 无法通过真实数据验收 MA10/MA60/MA120/BOLL/MACD
- 周线/月线/年线数据极少
- fallback 分支（price_history ≠ klines）在真实环境无法自然触发
- 无法产出完整的指标截图

**阻塞项**：需要刷新后端 K线缓存，使至少 2-3 只样本股票拥有 ≥60 根 K 线数据。
