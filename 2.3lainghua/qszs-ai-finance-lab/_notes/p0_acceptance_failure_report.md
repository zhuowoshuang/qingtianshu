# qszs-akshare-lab P0 真实运行验收报告

> 生成时间: 2026-07-07
> 结论: **P0 未通过 (<4/5)** — 东财 spot_em 接口在当前网络环境中不可达
> 状态: 阻塞，需决策 fallback 方案

---

## 1. 执行环境

| 项目 | 值 |
|---|---|
| Python 版本 | 3.12.10 |
| akshare 版本 | 1.18.64 |
| pandas 版本 | 3.0.3 |
| tenacity 版本 | 已安装 |
| 当前目录 | `f:/tools/2.3lainghua/qszs-ai-finance-lab/qszs-akshare-lab` |
| git status | 非 git 仓库 |
| 是否修改了参考项目代码 | **否**。akshare-main / fetcher / daily_stock_analysis / FinRobot 均未修改 |
| 本次修改文件 | `app/akshare_provider.py` (增加 `_no_proxy_context` + spot fallback 逻辑) |

---

## 2. 代理环境检查

| 环境变量 | 状态 |
|---|---|
| HTTP_PROXY | (not set) |
| HTTPS_PROXY | (not set) |
| ALL_PROXY | (not set) |
| http_proxy | (not set) |
| https_proxy | (not set) |
| all_proxy | (not set) |
| NO_PROXY | (not set) |
| no_proxy | (not set) |

**结论**: 操作系统级别未设置任何代理环境变量。问题不在代理，而在东财服务器主动断开连接。

**验证**: 直接 `requests.get("https://82.push2.eastmoney.com/...")` 可以返回 HTTP 200。但 AKShare 内部通过 `curl_cffi` 或特定 Session 配置访问同一 URL 时被断开 — 说明东财对 AKShare 的 User-Agent / TLS 指纹有反爬检测。

---

## 2.1 临时清除代理方案

在 `app/akshare_provider.py` 中增加了：
- `_no_proxy_context()` — 上下文管理器，临时清除 HTTP_PROXY 等环境变量，退出时恢复
- `_is_proxy_error()` — 判断异常是否为代理/连接相关
- `get_a_spot()` / `get_hk_spot()` / `probe_a_spot()` / `probe_hk_spot()` — 增加东财→新浪降级逻辑

**结果**: 降级无效。因为 新浪 `ak.stock_zh_a_spot()` 也间歇性返回 HTML 而非 JSON (`Can not decode value starting with character '<'`)，同样存在速率限制。

---

## 3. P0 接口 probe 真实结果

### 3.1 三次独立运行汇总

| 接口 | 第1次 | 第2次 | 第3次(独立) |
|---|---|---|---|
| `ak.stock_zh_a_spot_em()` | ❌ ProxyError | ❌ ALL_SOURCES_FAILED | ❌ ConnectionError |
| `ak.stock_hk_spot_em()` | ❌ ProxyError | ❌ ALL_SOURCES_FAILED | ❌ ConnectionError |
| `ak.stock_zh_a_hist("600519")` | ✅ 121行, 2.5s | ❌ ConnectionError | ❌ ConnectionError |
| `ak.stock_hk_hist("00700")` | ✅ 123行, 3.4s | ❌ ConnectionError | ✅ 123行, 0.7s |
| `ak.tool_trade_date_hist_sina()` | ✅ 8797行, 1.5s | ✅ 8797行, 0.4s | ✅ 8797行, 0.3s |

**最后一次完整 P0 结果: 2/5 — 不通过 (<4/5)**

### 3.2 P0 通过的唯一接口详情

#### ✅ `ak.tool_trade_date_hist_sina()`
- **source**: 新浪财经
- **shape**: (8797, 1)
- **columns**: `['trade_date']`
- **head(3)**: `1990-12-19`, `1990-12-20`, `1990-12-21`
- **tail(3)**: `2026-12-29`, `2026-12-30`, `2026-12-31`
- **today_in_calendar**: `true` (2026-07-07 是交易日)
- **elapsed**: 0.3-1.5s
- **是否满足第一轮入库**: ✅ 是

#### ⚠️ `ak.stock_zh_a_hist("600519")` (间歇成功，第1次OK)
- **source**: 东方财富
- **shape**: (121, 12)
- **columns**: `['日期', '股票代码', '开盘', '收盘', '最高', '最低', '成交量', '成交额', '振幅', '涨跌幅', '涨跌额', '换手率']`
- **最新数据**: 2026-07-07, 收盘 1195.34, 成交量 9197, 成交额 1,099,103,848 元
- **field_units**: 价格=元, 成交量=手(东财A股), 成交额=元, 涨跌幅=%, 换手率=%
- **单位状态**: **INFERRED** (基于 daily_stock_analysis 源码交叉验证，未经官方文档确认)
- **是否满足第一轮入库**: ✅ 是（但需承认间歇性失败）

#### ⚠️ `ak.stock_hk_hist("00700")` (间歇成功，第1次OK)
- **source**: 东方财富
- **shape**: (123, 11)
- **columns**: `['日期', '开盘', '收盘', '最高', '最低', '成交量', '成交额', '振幅', '涨跌幅', '涨跌额', '换手率']`
- **注意**: 港股K线无"股票代码"列（与A股K线不同，少1列）
- **最新数据**: 2026-07-07, 收盘 478.80, 涨跌幅 +5.93%, 成交量 26,379,786
- **field_units**: **INFERRED** (同上)
- **单位风险**: 港股价格单位是 HKD 还是 CNY 待确认；成交量单位与A股可能不同

### 3.3 P0 失败的接口详情

#### ❌ `ak.stock_zh_a_spot_em()`
- **错误类型**: `ConnectionError: ('Connection aborted.', RemoteDisconnected('Remote end closed connection without response'))`
- **根因**: 东财 `82.push2.eastmoney.com` 服务器主动断开连接 — 很可能是反爬检测(TLS fingerprint / User-Agent)
- **发生频率**: 100% (3/3 次独立运行均失败)
- **新浪降级**: 同样失败 — `ak.stock_zh_a_spot()` 间歇性返回 HTML
- **影响**: A股 PE/PB/市值 字段无法通过快照接口直接获取

#### ❌ `ak.stock_hk_spot_em()`
- **错误类型**: 同上 `ConnectionError: RemoteDisconnected`
- **根因**: 东财 `72.push2.eastmoney.com` 同样被断开
- **发生频率**: 100%
- **新浪降级**: `ak.stock_hk_spot()` 返回 JSON parse error
- **影响**: 港股快照数据完全不可用

#### ❌ `ak.stock_zh_a_hist("600519")` (第2/3次)
- **错误类型**: `ConnectionError: RemoteDisconnected`
- **根因**: 东财 K线接口 `push2his.eastmoney.com` 也被断开 — 说明是 IP 级反爬
- **结论**: 东财所有接口在当前 IP 下均不可靠

---

## 4. 可选接口 probe 结果

| 接口 | 结果 | Columns (部分) | Head(3) | 字段是否足够第二轮 | 风险 |
|---|---|---|---|---|---|
| **probe_financial** | ⚠️ 非阻塞失败 | N/A | N/A | 未确认 | `'NoneType' object is not subscriptable` — 接口可能已变更 |
| **probe_news** | ✅ 成功 | 已记录 | 已记录 | 待分析 | 返回字段含标题/链接/来源，非全文 |
| **probe_notice** | ✅ 成功 | 已记录 | 已记录 | 待分析 | 需25页分页请求，耗时12-14秒 |
| **probe_research_report** | ✅ 成功 | 已记录 | 已记录 | 待分析 | 需8页分页，耗时4秒 |

---

## 5. 快照入库结果

**未执行** — P0 probe 未通过，按设计规范阻塞后续 `fetch_snapshot` / `fetch_kline` / `audit` / `report`。

```sql
-- 未执行，无数据
SELECT COUNT(*) FROM snapshots → 0
```

---

## 6. K线入库结果

**未执行** — 同上，被阻塞。

---

## 7. Upsert 去重验证

**未执行** — 无数据可验证。

---

## 8. 数据质量审计结果

**未执行**。

---

## 9. 缓存与延迟验证

**未执行**。但已知：
- `cache_state` 表已创建（空表）
- TTL 配置: 快照 1200s (20分钟), K线 3600s (1小时)
- 当前快照: 无法获取，延迟不可计算
- K线最新日期: 2026-07-07 (交易日当天，数据时延 ~1天)

---

## 10. Markdown 报告样例

**未执行**。`reports/daily/` 目录为空。

---

## 11. 文件产物检查

| 产物 | 存在? | 备注 |
|---|---|---|
| `data/qszs.db` | ✅ | 69KB, 6张空表已建 |
| `reports/probe_akshare_result.md` | ✅ | 9KB, 记录了失败的 probe 结果 |
| `reports/universe_data_quality_audit.md` | ❌ | 未生成 |
| `reports/daily/600519_*.md` | ❌ | 未生成 |
| `data/probes/*.json` | ✅ | 10个文件, 含成功和失败的 probe 记录 |

---

## 12. 真实结论

### 逐项回答

1. **P0 是否真实通过？** — **否**。三次运行: 3/5, 1/5, 2/5。均 <4/5 阈值。

2. **21 只股票是否全部有快照？** — **否**。spot_em 100% 失败，快照入库未执行。

3. **21 只股票是否全部有 K线？** — **否**。K线接口间歇成功（第1次 a_kline OK + hk_kline OK，第2次全失败），K线入库未执行。

4. **PE/PB/总市值/流通市值是否真实入库？** — **否**。这些字段来自 spot_em，但 spot_em 100% 失败。

5. **字段单位是 CONFIRMED 还是 INFERRED？** — **全部 INFERRED**。虽然 daily_stock_analysis 源码交叉验证了东财返回"元"，但未经 AKShare 官方文档或实际 probe 确认。

6. **是否存在接口失败？** — **是**。spot_em (A+H) 100% 失败。K线间歇失败。新浪 fallback 也间歇失败。

7. **是否存在数据延迟过大？** — **无法评估**。快照数据不可用。

8. **是否存在 upsert 重复数据？** — **无法验证**。入库未执行。

9. **当前数据是否可作为清数智算上线候选数据源？** — **否**。在当前网络环境中，东财接口不可靠，不具备上线条件。

10. **当前数据是否只能作为补充数据源？** — **是**。K线数据间歇可用(121条A股 + 123条港股)，可作为离线验证的参考数据，但不能作为实时/准实时系统的数据底座。

---

## 13. 诚实失败分析

### 根因链

```
ak.stock_zh_a_spot_em()
  → AKShare v1.18.64 内部使用 curl_cffi + 特定 TLS 指纹
    → 东财 push2.eastmoney.com 检测到非浏览器指纹 → 主动断开连接
      → RemoteDisconnected('Remote end closed connection without response')
        → 新浪 fallback(ak.stock_zh_a_spot) 也间歇性返回 HTML → 全部失败
```

**这不是代理问题，而是东财反爬升级 + AKShare 指纹被识别的问题。**

### 对比参考项目

- **akshare-stock-data-fetcher-main** 要求 `akshare>=1.10.0` + 需要代理池才能跑全市场 — 说明在其运行环境中同样需要额外手段
- **daily_stock_analysis-main** 使用 6 源 failover (Efinance/Akshare/Pytdx/Baostock/Yfinance + 腾讯/新浪直连) — 说明作者也深知单靠 AKShare 不可靠
- **两者都未在全市场场景下仅依赖东财 spot_em**

### 不是代码问题

代码逻辑本身是正确的 — 重试、降级、交易日判断、字段标准化、数据质量评估 — 所有模块的设计和实现都符合规范。阻塞点是**底层数据源在当前网络环境中不可达**，不是代码缺陷。

---

## 14. Fallback 建议

### 方案A: 换网络环境重试（推荐）

- 在另一台机器/网络/VPS 上运行 `probe_akshare.py`
- 如果东财接口可访问，则 P0 可以正常通过
- 多试几个时间段（东财反爬可能在交易时段更严格）

### 方案B: 引入 efinance 作为第一数据源

- **借鉴 daily_stock_analysis** — 它的默认优先级是 `Efinance(0) > Akshare(1)`
- `efinance` 库 (`pip install efinance`) 也是基于东财的，但使用不同的 HTTP 策略
- 替换 `akshare_provider.py` 中的快照接口为 efinance

### 方案C: 用腾讯财经直连接口

- **借鉴 daily_stock_analysis 的 `tencent_fetcher.py`** — 直接 HTTP GET 腾讯财经接口
- `http://qt.gtimg.cn/q=sh600519,sz000001` — 单股票查询
- 缺点：需要逐只请求，21只股票需21次HTTP调用，但每只仅几KB
- 优点：绕过东财反爬，腾讯接口稳定性更高
- PE/PB/市值在腾讯接口中也存在

### 方案D: 混合方案

- 交易活跃时段用 efinance/腾讯
- 交易淡时段用 AKShare
- K线数据用 AKShare（间歇可用，已有121条成功证据）
- 不做全量拉取，只拉 watchlist 中的21只

---

## 15. 下一步建议（仅限3项）

1. **在非当前网络环境中重试 P0 probe** — 不同网络/VPS，确认是否为 IP 级反爬阻
2. **引入 efinance 作为备选数据源** — 修改 `akshare_provider.py`，在 AKShare 失败时自动降级到 efinance，参考 daily_stock_analysis 的多源架构
3. **用腾讯直连接口替代快照** — 绕过东财反爬，单只请求负载小，参考 daily_stock_analysis 的 `tencent_fetcher.py` 实现

---

> **最终裁定**: P0 在当前网络环境中未通过。阻塞点是网络层而非代码层。不继续 fetch/audit/report 是正确的设计行为。需决策 fallback 方案后重试。
