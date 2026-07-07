# 清数智算 — A股/港股开源数据源对标分析报告

> 调研日期：2026-07-07 | 模式：只读调研 | 未修改清数智算代码
>
> 对 6 个开源项目做能力对标，判断哪些设计可用于清数智算的真实数据可行性验证。

---

## 0. 调研范围

| # | 项目 | 仓库 | 状态 |
|---|------|------|------|
| 1 | daily_stock_analysis | ZhuLinsen/daily_stock_analysis | ✅ 活跃 (31K+ stars) |
| 2 | AKShare | akfamily/akshare | ✅ 活跃 (Python 财经数据接口库) |
| 3 | akshare-stock-data-fetcher | VeKiner/akshare-stock-data-fetcher | ❌ 未找到（可能已改名/归档/私有） |
| 4 | free-quote | CTradeExchange/free-quote → AllTick | ⚠️ 已迁移至 AllTick 商业产品 |
| 5 | Ashare | mpquant/Ashare | ✅ 稳定（单文件轻量工具） |
| 6 | adata | 1nchaos/adata | ✅ 活跃 (2.2K+ stars, 2024年迭代至v2.9.5) |

---

## 1. 各项目详细分析

### 1.1 ZhuLinsen/daily_stock_analysis

**项目定位**：LLM 驱动的多市场股票智能分析系统，自动生成每日决策仪表盘并多渠道推送。

| 维度 | 评估 |
|------|------|
| **数据覆盖** | A股 + 港股 + 美股 + 日股 + 韩股 |
| **A股支持** | ✅ AKShare/Tushare/Baostock/Pytdx 多数据源 |
| **港股支持** | ✅ YFinance 为主，Longbridge(长桥) 可接实时行情 |
| **K线支持** | ✅ 日线/周线/月线，通过 AKShare + YFinance |
| **实时性** | ⚠️ GitHub Actions 定时运行（非实时），长桥接口可获实时行情 |
| **报告/AI** | ✅ **核心能力**：Gemini/DeepSeek/Qwen/Claude 多模型生成每日分析报告，含买卖点位 + 检查清单 |
| **技术栈** | Python + FastAPI + React + GitHub Actions |

**可借鉴模块**：
- 🟢 **AI 报告 prompt 设计**：系统化的分析框架（市场情绪→机会风险→仓位建议→关键观察点），清数智算的 `ai_service.py` prompt 可以参照优化
- 🟢 **多数据源降级策略**：AKShare → Tushare → Baostock 的 fallback 链条，与清数智算现有的 Tushare → iFinD → BaoStock 架构一致，可学习其错误处理方式
- 🟢 **多模型切换**：支持 OpenAI 兼容接口（DeepSeek/Qwen/Claude 等），清数智算目前只支持 DeepSeek，可扩展
- 🟢 **GitHub Actions 免费调度**：无需服务器即可定时运行，适合原型验证阶段

**不适合清数智算的部分**：
- 🔴 整个系统是独立的 Web 应用，与清数智算架构完全不同，不应直接迁移
- 🔴 它的数据管道深度依赖 AKShare 爬虫，稳定性依赖第三方网站（92.1% API 成功率）
- 🔴 内置交易纪律（乖离率>5%标记危险等）偏个人投资者，不适合机构级产品

---

### 1.2 AKShare（akfamily/akshare）

**项目定位**：完全免费的 Python 财经数据接口库，覆盖 A股/港股/美股/期货/基金/加密货币。

| 维度 | 评估 |
|------|------|
| **数据覆盖** | A股 100% / 港股 60% / 美股 40% / 期货/基金/加密货币 |
| **A股支持** | ✅ **全面**：实时行情、历史K线(日/周/月/分钟)、财务报表、估值、资金流向、龙虎榜、概念板块 |
| **港股支持** | ⚠️ 部分：`stock_hk_spot_em()`(实时行情)、`stock_hk_daily()`(日线)、港股财务指标 |
| **K线支持** | ✅ `stock_zh_a_hist()` 日/周/月/分钟K线，含前复权/后复权 |
| **实时性** | ⚠️ 3-5分钟延迟，分钟线数据有5分钟延迟 |
| **报告/AI** | ❌ 纯数据接口，无 AI 能力 |

**关键 API 接口（与清数智算缺口对应）**：

| 清数智算当前缺口 | AKShare 对应接口 | 备注 |
|---|---|---|
| PE/PB/总市值 | `stock_zh_a_spot_em()` | 全市场实时快照，含市盈率/市净率/总市值/流通市值 |
| PE/PB 历史序列 | `stock_zh_valuation_baidu()` | 百度估值接口，可获每日 PE/PB/PS 历史 |
| 股息率 | `stock_history_dividend_detail()` | 分红送股明细，需自行计算股息率 |
| 财务指标(ROE/EPS/毛利率) | `stock_financial_analysis_indicator()` | 80+指标，含ROE/EPS/毛利率/资产负债率等 |
| 新闻 | `get_news_data()` (akshare-one) | 个股相关新闻 |
| 研报 | `get_stock_research_report()` (akshare-one) | 机构研报数据 |
| 港股K线 | `stock_hk_daily()` | 港股历史行情 |
| 概念板块 | `stock_board_concept_name_em()` | 概念板块列表 |

**可借鉴模块**：
- 🟢 **估值字段补齐**：`stock_zh_a_spot_em()` 可一次性补齐 PE/PB/总市值（清数智算当前全为 None）
- 🟢 **财务指标补充**：`stock_financial_analysis_indicator()` 提供 80+ 指标，远超当前 555 条财务记录
- 🟢 **港股数据补充**：`stock_hk_daily()` + 港股财务接口，弥补清数智算港股覆盖不足
- 🟢 **新闻/研报接入**：`get_news_data()` + `get_stock_research_report()` 可替换当前的模板化假新闻

**不适合清数智算的部分**：
- 🔴 **稳定性风险**：API 成功率仅 92.1%，依赖第三方网站页面结构，源站改版会导致接口失效
- 🔴 **不应作为主数据源**：适合作为 Tushare 的降级补充，不应替换 Tushare 主链路
- 🔴 **港股覆盖仅 60%**：不足以作为港股主数据源
- 🔴 **不支持实时推送**：3-5分钟延迟，不适合实时行情展示

---

### 1.3 VeKiner/akshare-stock-data-fetcher

**项目定位**：未找到。

经过多渠道搜索（GitHub、Web、中文社区），未发现名为 `VeKiner/akshare-stock-data-fetcher` 的开源项目。可能的原因：
- 项目已改名或归档
- 仓库已设为私有
- 项目名称有误

**建议**：跳过此项目，其功能可由 AKShare 原生接口直接覆盖。

---

### 1.4 CTradeExchange/free-quote（→ AllTick）

**项目定位**：原开源免费实时股票行情 API，现已迁移至 AllTick 商业产品。

| 维度 | 评估 |
|------|------|
| **数据覆盖** | A股 + 港股 + 美股 + 外汇 + 加密货币 |
| **A股支持** | ✅ 实时行情 + 5档盘口 + K线 |
| **港股支持** | ✅ 实时行情 + 10档盘口 + K线 |
| **K线支持** | ✅ HTTP 批量K线查询 + WebSocket 实时推送 |
| **实时性** | ✅ **核心优势**：WebSocket 实时推送，毫秒级延迟 |
| **报告/AI** | ❌ 纯行情数据，无 AI 能力 |

**可借鉴模块**：
- 🟢 **WebSocket 实时推送架构**：如果清数智算未来需要实时行情，AllTick 的 pub/sub 模式是参考
- 🟢 **多档盘口数据**：5档/10档买一卖一，券商级展示的参考

**不适合清数智算的部分**：
- 🔴 **已商业化**：原开源仓库已归档，现为 AllTick 商业产品，有免费额度但有限制
- 🔴 **实时行情不是当前优先级**：清数智算当前核心矛盾是数据覆盖和单位一致性，不是实时性
- 🔴 **接入成本高**：需要 WebSocket 客户端 + 心跳维护 + 断线重连，增加系统复杂度
- 🔴 **当前不应接入**：在补完 PE/PB/市值/股息率之前，实时行情是过度工程

---

### 1.5 mpquant/Ashare

**项目定位**：极轻量 A 股行情工具，单文件 `Ashare.py`，新浪+腾讯双数据源。

| 维度 | 评估 |
|------|------|
| **数据覆盖** | A股（沪深） |
| **A股支持** | ✅ 分钟线(1m/5m/15m/30m/60m) + 日线 + 周线 + 月线 |
| **港股支持** | ❌ **不支持** |
| **K线支持** | ✅ 多周期 OHLCV，输出 DataFrame |
| **实时性** | ⚠️ 取决于新浪/腾讯接口延迟（通常 3-15秒） |
| **报告/AI** | ❌ 纯数据工具 |

**可借鉴模块**：
- 🟢 **双数据源热备切换**：新浪主 + 腾讯备，自动故障切换。清数智算可以借鉴这个模式增强 provider_router 的降级逻辑
- 🟢 **极简设计理念**：单文件即用，零依赖（除 pandas）。清数智算的新数据源封装可以参照

**不适合清数智算的部分**：
- 🔴 **不支持港股**：无法用于清数智算的港股行情需求
- 🔴 **无 PE/PB/财务数据**：仅返回 OHLCV，不能补齐估值缺口
- 🔴 **新浪/腾讯接口不稳定**：免费接口可能随时变动，已有多次失效记录
- 🔴 **不适合作为独立数据源**：功能太单一，只能作为临时行情查看工具

---

### 1.6 1nchaos/adata

**项目定位**：免费开源 A 股量化数据库，多数据源融合（东方财富/同花顺/新浪/腾讯/百度），专注行情数据。

| 维度 | 评估 |
|------|------|
| **数据覆盖** | A股（沪深京） |
| **A股支持** | ✅ 日/周/月/分钟K线、实时行情、五档盘口、资金流向、概念板块、财务指标、龙虎榜、情绪数据 |
| **港股支持** | ❌ **不支持**（专注 A 股） |
| **K线支持** | ✅ `stock.market.get_market()` 支持 5min/15min/60min/日/周/月 |
| **实时性** | ⚠️ 分钟级（与 AKShare 类似，多数据源融合） |
| **报告/AI** | ❌ 纯数据接口 |

**关键 API 与清数智算缺口对应**：

| 清数智算当前缺口 | adata 对应接口 | 备注 |
|---|---|---|
| 概念板块 | `stock.info.all_concept_code_ths()` / `all_concept_code_east()` | 同花顺+东财双源概念 |
| 行业分类 | `stock.info.get_industry_sw()` | 申万一二级行业分类 |
| 资金流向 | `stock.market.get_capital_flow()` | 个股+概念资金流 |
| 核心财务 | `stock.finance.get_core_index()` | 核心财务指标 |
| 股票板块归属 | `stock.info.get_plate_east()` | 股票所属行业/地域/概念 |
| 龙虎榜 | `stock.market.get_lhb_detail()` | 龙虎榜明细 |
| 情绪数据 | 融资融券、北向资金、人气榜 | 多维度情绪指标 |

**可借鉴模块**：
- 🟢 **概念板块映射**：清数智算现有 `concept_mapping.json` 是本地静态文件，adata 可以动态获取概念列表
- 🟢 **申万行业分类**：比清数智算当前简单的 industry 字段更专业
- 🟢 **多数据源代理切换**：`adata.proxy(is_proxy=True, ip='...')` 内置代理机制，清数智算可以借鉴
- 🟢 **资金流向**：补充清数智算缺失的个股资金流数据

**不适合清数智算的部分**：
- 🔴 **不支持港股**：与 Ashare 一样，adata 专注 A 股
- 🔴 **同样是爬虫数据源**：依赖东方财富/同花顺等网站，稳定性不如 Tushare
- 🔴 **版本迭代快但 API 可能变**：2024年从 v2.0 到 v2.9.5 大版本迭代 9 次，API 稳定性存疑
- 🔴 **不建议作为主数据源**：适合做概念/情绪数据的补充

---

## 2. 对标总结

### 2.1 哪个项目最适合补 A 股实时行情？

**短期（当前轮）**：**AKShare `stock_zh_a_spot_em()`** — 免费、无需注册、覆盖全市场、含 PE/PB/市值，3-5分钟延迟可接受。

**中期（下一阶段）**：**AllTick (free-quote 继承者)** — WebSocket 毫秒级实时推送 + 多档盘口，适合券商级展示。但需评估免费额度是否够用。

**不推荐**：Ashare（功能太单一，无港股） / adata（专注A股且无实时推送优势）

### 2.2 哪个项目最适合补港股行情/K线？

**AKShare `stock_hk_daily()` + `stock_hk_spot_em()`** — 港股日线 + 实时快照，免费且数据格式与 A 股接口一致。

**备选**：daily_stock_analysis 的 Longbridge(长桥) 接入方式 — 可获实时港股行情，但需要长桥账号。

**注意**：AKShare 港股覆盖率仅 60%，可能缺少部分港股标的。

### 2.3 哪个项目最适合补 PE/PB/市值/股息率？

**🏆 AKShare `stock_zh_a_spot_em()`** — 一举补齐 PE(市盈率-动态)、PB(市净率)、总市值、流通市值。一次性获取全市场数据。

**辅以**：
- `stock_zh_valuation_baidu()` 获取 PE/PB 历史序列（用于 K线图中的估值带）
- `stock_history_dividend_detail()` 获取分红数据（自行计算股息率）

**为什么不是 adata**：adata 的 `get_core_index()` 也能获取财务指标，但 AKShare 的接口更成熟，社区更大。

### 2.4 哪个项目最适合补新闻/公告/基本面？

**🏆 AKShare（akshare-one 封装）**：
- `get_news_data(symbol)` — 个股新闻
- `get_stock_research_report(symbol)` — 机构研报
- `stock_financial_analysis_indicator(symbol)` — 80+ 财务指标（ROE/EPS/毛利率/资产负债率/营业利润率/现金流等）

**AI 舆情补充**：daily_stock_analysis 的新闻搜索方案（Anspire AI Search + Tavily + Brave Search 等）可作为舆情分析的参考。

### 2.5 哪个项目最适合补 AI 报告生成？

**🏆 ZhuLinsen/daily_stock_analysis**：
- 多模型支持（Gemini/DeepSeek/Qwen/Claude/Ollama）
- 系统化的分析框架 prompt（市场情绪→机会风险→仓位建议→关键观察点）
- 内置交易纪律规则

**清数智算可借鉴**：
- 扩展 `ai_service.py` 支持多模型（当前仅 DeepSeek）
- 优化 prompt 模板，增加更结构化的分析框架
- 参考其"检查清单"设计（如乖离率>5%、MA多头排列等）

**不借鉴的**：daily_stock_analysis 的整体架构（独立项目，无法集成）

### 2.6 清数智算当前不应该借鉴哪些复杂功能？

| 功能 | 为什么不现在做 | 什么时候做 |
|------|---------------|-----------|
| **WebSocket 实时行情** | 数据基础未夯实（PE/PB/市值仍为空），实时行情是过度工程 | PE/PB/市值补齐后再考虑 |
| **多模型 AI 路由** | 当前 DeepSeek 都没配置好，先让一个模型跑通 | AI 功能稳定后扩展 |
| **GitHub Actions 调度** | 清数智算有自己的 APScheduler，不需要额外调度层 | 不需要 |
| **多档盘口数据** | 当前连基本的估值字段都不完整，不需要 Level-2 数据 | 数据闭环完善后 |
| **自动交易/下单** | 金融合规风险极高，且不在清数智算定位内 | 永远不要做 |
| **加密货币/期货** | 清数智算定位是 A股+港股中长期基本面，不需要 | 不需要 |
| **daily_stock_analysis 全系统** | 完全不同的架构，不是组件可直接集成 | 只借鉴设计思路 |

---

## 3. 数据源架构建议

### 当前清数智算数据架构

```
Tushare(主) → iFinD(次) → BaoStock(降级) → Mock(演示)
            ↓
      SQLite DB → FastAPI → Next.js
                 ↓
         缺口: PE/PB/市值/股息率全部为 None
         缺口: 财务仅覆盖 555条(7%)
         缺口: 新闻为模板化假数据
```

### 建议补充后的架构（仅思路，本轮不实施）

```
Tushare(主: K线/财务) ──→ provider_router ──→ SQLite DB ──→ API
AKShare(补: PE/PB/市值/股息率/新闻/研报) ──┘
iFinD(次: 实时解释/AI辅助) ──────────────────┘
BaoStock(降级: 长周期K线) ───────────────────┘

新增数据流:
1. AKShare stock_zh_a_spot_em() → 全量 PE/PB/市值 快照 → daily_prices 表
2. AKShare stock_financial_analysis_indicator() → 扩展财务字段 → financial_metrics 表
3. AKShare get_stock_research_report() → 替换假研报 → research_reports 表
4. AKShare get_news_data() → 接入真实新闻 → company_news_service
```

---

## 4. 下一轮最多 3 个落地建议

### 建议 1（本周可做）：用 AKShare 补齐 PE/PB/市值估值字段

**具体做法**：
- 写一个 `scripts/backfill_valuation_from_akshare.py`，对 small_real_universe 的 13 只股票
- 调用 `ak.stock_zh_a_spot_em()` 获取 PE/PB/总市值/流通市值
- 更新 `daily_prices` 表的最新一条记录
- 不替换 Tushare 主链路，仅做字段补充

**预期效果**：清数智算当前"总市值/股息率 全部为 None"的问题得到解决。

**风险**：AKShare 接口稳定性不如 Tushare（92.1%），需加重试+fallback 逻辑。

### 建议 2（下周可做）：用 AKShare 扩展财务数据并修复 ROE 单位

**具体做法**：
- 调用 `stock_financial_analysis_indicator()` 获取 80+ 财务指标
- 与现有 `financial_metrics` 表字段对齐（ROE/EPS/毛利率/资产负债率/营业利润率等）
- **修复 ROE 双数据源单位不一致问题**：统一将 "2026Q1" 格式的 ROE 从小数转为百分比（×100）
- 对 small_real_universe 的 13 只股票跑一遍

**预期效果**：财务覆盖从 555 条显著提升，ROE 展示不再出现 "0.11%" 的误导。

### 建议 3（下下周可做）：接入真实新闻/研报，替换 Mock 数据

**具体做法**：
- 用 AKShare 的 `get_news_data()` 和 `get_stock_research_report()` 替换 `MockProvider` 的模板化假新闻
- 在 `company_news_service.py` 中实现 AKShare 数据源适配
- 个股详情页展示真实新闻标题和日期

**预期效果**：消除"模板化假新闻"这个审计发现的假功能问题。

---

## 5. 汇总决策表

| 能力缺口 | 首选方案 | 次选方案 | 不适合 |
|---|---|---|---|
| A股 PE/PB/市值 | **AKShare `stock_zh_a_spot_em()`** | adata `get_market()` | Ashare (无估值) |
| A股 股息率 | **AKShare `stock_history_dividend_detail()`** | 自行计算 | — |
| A股 财务指标 | **AKShare `stock_financial_analysis_indicator()`** | adata `get_core_index()` | Ashare (无财务) |
| A股 新闻 | **AKShare `get_news_data()`** | daily_stock_analysis 搜索方案 | — |
| A股 研报 | **AKShare `get_stock_research_report()`** | 东方财富直接爬 | — |
| A股 概念板块 | **adata `all_concept_code_ths()`** | AKShare `stock_board_concept_name_em()` | — |
| 港股 K线 | **AKShare `stock_hk_daily()`** | daily_stock_analysis Longbridge | Ashare (无港股) |
| 港股 财务 | **AKShare 港股财务接口** | YFinance | adata (无港股) |
| 实时行情推送 | **AllTick WebSocket** (未来) | — | AKShare (分钟级延迟) |
| AI 报告优化 | **daily_stock_analysis prompt 设计** | — | adata/Ashare (无AI) |

---

*本报告由 AI 基于公开信息调研生成，所有结论基于 2026-07-07 的公开资料。未修改清数智算代码。*
*数据源: GitHub, HelloGitHub, CSDN, 知乎, 腾讯云, DeepWiki, GitCode, SourcePulse*
