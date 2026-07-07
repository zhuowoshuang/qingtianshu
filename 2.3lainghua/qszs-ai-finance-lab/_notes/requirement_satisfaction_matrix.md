# qszs-akshare-lab 需求满足矩阵

> 生成时间: 2026-07-07
> 依据: `_notes/four_project_specialization_analysis.md` 的源码拆解结论
> 本轮边界: 只读分析，不写代码，不修改任何项目，不安装依赖，不运行接口

---

## 0. 本轮边界

| 边界项 | 说明 |
|---|---|
| 是否修改代码 | **否**。未修改四个参考项目和 qszs-akshare-lab |
| 是否运行接口 | **否**。所有 AKShare 字段结论均来自源码阅读 + 交叉验证，未实际调用 |
| 是否安装依赖 | **否** |
| 依据文件 | `_notes/four_project_specialization_analysis.md` |
| 仍然不确定的地方 | (1) `stock_financial_analysis_indicator_em()` 的具体字段名和单位(源码中未曾逐行阅读该大文件)；(2) `stock_news_em()` 返回的新闻是全文还是摘要；(3) `stock_history_dividend()` 是否直接返回股息率；(4) 港股财务接口 `stock_financial_hk_analysis_indicator_em()` 的返回字段。以上 4 项必须通过 `scripts/probe_akshare.py` 实际调用后确认 |

---

## 1. 总结论

### 这个验证项目是否可行？

**可行**。27 个需求中：
- **14 个 YES**（第一轮即可满足）
- **7 个 PARTIAL**（框架可搭，具体字段需 probe 确认）
- **2 个 LATER**（第二轮/第三轮实现）
- **4 个 DO_NOT_DO**（验证仓不应该做）

核心路径（AKShare → SQLite → 字段标准化 → 数据质量标注 → Markdown 报告）四个项目均提供了清晰的源码证据和工程模式，不存在原理上的阻塞点。

### 最小可行版本能满足哪些核心需求？

第一轮 8 个需求：
1. A股快照行情 — `ak.stock_zh_a_spot_em()` ✅
2. 港股快照行情 — `ak.stock_hk_spot_em()` ✅
3. A股日K线 — `ak.stock_zh_a_hist()` ✅
4. 港股日K线 — `ak.stock_hk_hist()` ✅
5. PE/PB/总市值/流通市值 — 快照接口自带 ✅
6. SQLite 入库 + upsert — 借鉴 fetcher 的 MongoDB → 改造 ✅
7. 字段单位标准化 — 借鉴 daily_stock_analysis 的 STANDARD_COLUMNS + safe_float ✅
8. READY/PARTIAL/NOT_READY 数据质量 — 四个项目均无但可自己实现 ✅

### 哪些需求必须通过实际 AKShare probe 才能确认？

1. **财务指标的具体字段名和单位** — 源码中未曾逐行阅读 `stock_finance_sina.py`(文件过大)，是否直接返回 ROE(%) 还是小数、EPS 是元还是其他单位、报告期格式是 `YYYYQ1` 还是 `YYYY-MM-DD`，必须 probe
2. **股息率的获取方式** — 四个项目均未直接使用股息率字段，需要通过 `ak.stock_history_dividend()` 间接计算
3. **新闻接口是否返回摘要全文** — `ak.stock_news_em(symbol)` 返回什么字段，能否直接用于 Markdown 报告
4. **港股财务接口** — `ak.stock_financial_hk_analysis_indicator_em()` 是否和 A股财务接口返回同样字段

### 哪些需求当前不应该做？

1. **多 Agent 投研** — FinRobot 的 8-Agent 流水线依赖 AutoGen + OpenAI + FMP，完全不适合
2. **多模型切换** — daily_stock_analysis 的 litellm 路由是生产级需求，验证仓一个模型足够
3. **飞书/企业微信推送** — 验证仓本地 Markdown 输出即可
4. **全市场采集** — 8-20只小池是验证目的，全市场是生产目的

### 最大技术风险是什么？

**AKShare 接口不稳定性**。东财的反爬策略持续升级，接口返回值可能随版本变化。但风险可控：
- 小股票池(8只)即使接口被封，影响范围有限
- 三个参考项目均稳定使用这些接口(fetcher 用 `>=1.10.0`，daily_stock_analysis 当前版本也在用)
- 备源路径明确(东财→新浪→腾讯)

---

## 2. 需求满足总表

| # | 需求 | 满足状态 | 首选参考项目 | 需要自己实现吗 | 证据路径 | 第一轮是否做 | 验证方式 | 风险 |
|---|---|---|---|---|---|---|---|---|
| 1 | A股快照行情 | **YES** | daily_stock_analysis | ✗ | `akshare_fetcher.py:952-1051` 使用 `ak.stock_zh_a_spot_em()` 获取全量快照，字段含量比/PE/PB/市值 | ✅ 是 | `probe_akshare.py` 打印 columns | 东财反爬可能导致间歇失败 |
| 2 | 港股快照行情 | **YES** | daily_stock_analysis | ✗ | `akshare_fetcher.py:1487-1527` 使用 `ak.stock_hk_spot_em()` 获取港股快照，含PE/PB/市值 | ✅ 是 | `probe_akshare.py` 打印 columns | 港股代码需5位数字，补零逻辑需验证 |
| 3 | A股 K线 | **YES** | daily_stock_analysis | ✗ | `akshare_fetcher.py:489-539` 三级降级: 东财→新浪→腾讯，日/周/月线，前复权 | ✅ 是 | `probe_akshare.py` 拉取600519最近120天 | 复权参数需确认 |
| 4 | 港股 K线 | **YES** | daily_stock_analysis | ✗ | `akshare_fetcher.py:807-869` 使用 `ak.stock_hk_hist()`，日/周/月线，前复权 | ✅ 是 | `probe_akshare.py` 拉取00700最近120天 | 港股交易日历与A股不同 |
| 5 | PE/PB/总市值/流通市值 | **YES** | daily_stock_analysis | ✗ | `akshare_fetcher.py:1020-1042`: 快照接口自带 `市盈率-动态`/`市净率`/`总市值`/`流通市值` | ✅ 是 | SQL `SELECT pe_ratio, pb_ratio FROM snapshots WHERE code='600519'` | PE 是动态PE，非静态或TTM |
| 6 | 股息率 | **PARTIAL** | akshare-main | ✅ 需要自己计算 | `akshare/stock_fundamental/stock_finance_sina.py:307` 有 `stock_history_dividend()` 接口 | ❌ 否(第二轮) | probe 确认 `stock_history_dividend()` 是否返回每股分红 | 四个参考项目均未直接使用股息率字段，需间接计算 |
| 7 | ROE/EPS/毛利率/净利率/资产负债率 | **PARTIAL** | akshare-main | ✅ 需要 probe 验证 | `akshare/stock_fundamental/stock_finance_sina.py:181` 有 `stock_financial_analysis_indicator_em()` | ❌ 否(第二轮) | probe 打印 columns + head(3)，确认字段名和单位 | **字段名和单位未经源码验证** |
| 8 | 营收/净利润/经营现金流/自由现金流 | **PARTIAL** | akshare-main | ✅ 需要 probe 验证 + 计算 | `stock_finance_sina.py:24` 有 `stock_financial_report_sina()`(三大报表)；自由现金流需由经营现金流-资本支出计算 | ❌ 否(第二轮) | probe 确认字段名和单位 | 自由现金流需要额外计算 |
| 9 | 新闻 | **PARTIAL** | akshare-main | ✅ 需要 probe 验证 | `akshare/news/news_stock.py:15` 有 `stock_news_em(symbol)`，但返回字段未在源码中确认 | ❌ 否(第二轮) | probe 调用 `stock_news_em('600519')` 确认字段 | 可能是标题+链接摘要，非全文 |
| 10 | 公告 | **PARTIAL** | akshare-main | ✅ 需要 probe 验证 | `akshare/stock_fundamental/stock_notice.py:133` `stock_notice_report()` + line 151 `stock_individual_notice_report()` | ❌ 否(第二轮) | probe 确认返回字段 | 巨潮接口可能有限制或需要翻页 |
| 11 | 研报 | **PARTIAL** | akshare-main + FinRobot | ✅ probe + 借鉴结构 | `akshare/stock_feature/stock_research_report_em.py:16` `stock_research_report_em(symbol)`；FinRobot 提供研报章节结构参考 | ❌ 否(第三轮) | probe 确认研报字段 | 东财研报可能是评级+目标价摘要，非全文 |
| 12 | 数据来源标注 | **YES** | daily_stock_analysis | ✗ 借鉴模式 | `realtime_types.py:94-100` `RealtimeSource` 枚举设计: `AKSHARE_EM`/`AKSHARE_SINA`/`TENCENT`/`EFINANCE` | ✅ 是 | `snapshots.source` / `kline_daily.source` 字段非空 | 需在 normalizer 中为每条数据打 source 标签 |
| 13 | 字段单位标准化 | **YES** | daily_stock_analysis | ✗ 借鉴模式 | `base.py:40` `STANDARD_COLUMNS` + `realtime_types.py:34-91` `safe_float()`/`safe_int()` + `akshare_fetcher.py:871-906` `_normalize_data()` | ✅ 是 | 快照表中 `total_mv` 单位统一为元，`pe_ratio` 为倍数 | 不同接口返回的市值单位可能不同(元/万元/亿元) |
| 14 | 数据更新时间 | **YES** | daily_stock_analysis | ✗ 借鉴模式 | `base.py:1698-1719` `_enrich_realtime_quote()` 设置 `fetched_at` + `provider_timestamp`；报告中的"更新时间"字段 | ✅ 是 | `snapshots.fetched_at` 字段非空 | 需区分接口返回时间和本地入库时间 |
| 15 | 缺失字段标注 | **YES** | — | ✅ 自己实现 | 四个项目均无完整的缺失字段标注模块，但 daily_stock_analysis 的 `_quote_needs_supplement()` (base.py:2001-2006) 提供了补充字段的思路 | ✅ 是 | `data_quality.missing_fields` JSON 数组非空时包含缺失字段列表 | 需定义每类数据的"必填字段"集合 |
| 16 | READY/PARTIAL/NOT_READY | **YES** | — | ✅ 自己实现 | 四个项目均无此设计，但 daily_stock_analysis 有 `has_basic_data()` (`realtime_types.py`) 做基本数据验证 | ✅ 是 | `SELECT DISTINCT status FROM data_quality` 返回三种状态 | 规则需在 probe 后根据实际字段调整 |
| 17 | SQLite 入库 | **YES** | akshare-stock-data-fetcher | ✗ 借鉴改造 | `stock_zh_a_spot_em.py:48-66` MongoDB `find_one→update_one(upsert=True)` → 改造为 SQLite `INSERT ... ON CONFLICT DO UPDATE` | ✅ 是 | `.db` 文件存在且表结构符合 DDL | SQLite 写入需注意并发控制 |
| 18 | upsert 去重 | **YES** | akshare-stock-data-fetcher | ✗ 借鉴模式 | `stock_zh_a_spot_em.py:46` 按 date 字段去重；MongoDB `upsert=True` → SQLite `PRIMARY KEY (code, date) + ON CONFLICT DO UPDATE` | ✅ 是 | 同一 code+date 反复 upsert 不会产生重复行 | — |
| 19 | retry/timeout/失败日志 | **YES** | daily_stock_analysis + fetcher | ✗ 借鉴两个项目 | daily_stock_analysis `akshare_fetcher.py:443-448` tenacity `@retry`; fetcher `stock_zh_a_hist_min_em.py:150-165` 失败重试列表 + `perfect.txt`/`retry.txt` | ✅ 是 | `fetch_log` 表有记录；同一股票第2次运行不会重复失败 | — |
| 20 | 交易日判断 | **YES** | akshare-stock-data-fetcher | ✗ 直接复用 | `stock_zh_a_spot_em.py:12-21` `get_today_trading_date()`: 调用 `ak.tool_trade_date_hist_sina()` + 判断今天是否在日历中 | ✅ 是 | 非交易日运行脚本输出"今天不是交易日" | 交易日历接口本身也可能失败 |
| 21 | K线前端展示 | **LATER** | daily_stock_analysis(React) + FinRobot(mplfinance) | ✅ 第二轮实现 | `apps/dsa-web/` React+ECharts 前端；FinRobot `finrobot/functional/charting.py` mplfinance | ❌ 否 | — | 第一轮不需要前端 |
| 22 | Markdown 数据摘要报告 | **YES** | daily_stock_analysis | ✗ 借鉴格式 | `bot/commands/analyze.py:94-100` `BotResponse.markdown_response()` 模式；`src/notification.py` 报告组装 | ✅ 是 | `reports/daily/600519_2026-07-07.md` 包含快照表+K线表+质量标签 | — |
| 23 | AI 研究观察报告 | **LATER** | daily_stock_analysis + FinRobot | ✅ 第三轮实现 | daily_stock_analysis `base_agent.py` prompt 分离模式；FinRobot 4维度分析框架 | ❌ 否 | — | 需额外配置 LLM API key |
| 24 | 多 Agent 投研 | **DO_NOT_DO** | FinRobot | — | FinRobot `agent_library.py` 10 角色 + `workflow.py` AutoGen 编排，依赖 pyautogen + OpenAI + FMP/Finnhub 付费 API | ❌ 否 | — | 验证仓不需要8-Agent复杂系统，单Agent+简单prompt足够 |
| 25 | 多模型切换 | **DO_NOT_DO** | daily_stock_analysis | — | `src/agent/litellm_route_resolution.py` 多模型路由，150+ 配置变量 | ❌ 否 | — | 验证仓只需一个模型(DeepSeek)，多模型路由是生产级过度设计 |
| 26 | 飞书/企业微信推送 | **DO_NOT_DO** | daily_stock_analysis | — | `bot/platforms/feishu_stream.py:524-681` WebSocket 长连接；`notification_sender/` 13 个渠道 | ❌ 否 | — | 验证仓本地 Markdown 输出即可，推送矩阵需要应用注册+公网+运维 |
| 27 | 未来迁移回清数智算主项目 | **YES** | — | ✅ 架构预留 | `akshare_provider.py`/`normalizer.py`/`data_quality.py`/`indicators.py` 设计为纯 Python 模块，与数据库无关 | ❌ 否(远期) | 模块可被 import 且不依赖 SQLite 路径硬编码 | 需在 config.py 中抽象 DB 路径 |

---

## 3. 第一轮必须满足的需求

第一轮聚焦 **数据采集 + 标准化 + 质量评估** 的最小闭环，共 8 项：

| # | 需求 | 实现方式 | 参考项目 | 需要创建的文件 | 验证命令 | 成功标准 |
|---|---|---|---|---|---|---|
| 1 | **A股快照行情** | 调用 `ak.stock_zh_a_spot_em()` → 全量拉取 → 按 `watchlist.json` 过滤 → 调用 `storage.upsert_snapshots()` | daily_stock_analysis `akshare_fetcher.py:952-1051` | `app/akshare_provider.py`, `scripts/fetch_snapshot.py` | `python -m scripts.fetch_snapshot` | `SELECT COUNT(*) FROM snapshots WHERE market='a'` = 5 |
| 2 | **港股快照行情** | 调用 `ak.stock_hk_spot_em()` → 失败降级 `ak.stock_hk_spot()` → 过滤 → upsert | daily_stock_analysis `akshare_fetcher.py:1487-1567` | 同上 `akshare_provider.py` | `python -m scripts.fetch_snapshot` | `SELECT COUNT(*) FROM snapshots WHERE market='hk'` = 3 |
| 3 | **A股日K线** | 遍历 watchlist 中每只A股 → `ak.stock_zh_a_hist(symbol, period='daily', start, end, adjust='qfq')` | daily_stock_analysis `akshare_fetcher.py:533-539` | `scripts/fetch_kline.py` | `python -m scripts.fetch_kline` | 5只A股每只 >= 60条K线，OHLCV字段无null |
| 4 | **港股日K线** | 遍历 watchlist 中每只港股 → `ak.stock_hk_hist(symbol, period='daily', start, end, adjust='qfq')` | daily_stock_analysis `akshare_fetcher.py:840-846` | 同上 `fetch_kline.py` | `python -m scripts.fetch_kline` | 3只港股每只 >= 40条K线(港股交易日较少) |
| 5 | **PE/PB/市值** | 快照接口自带 `市盈率-动态`/`市净率`/`总市值`/`流通市值`，在 normalizer 中做字段映射 + 单位标准化 | daily_stock_analysis `akshare_fetcher.py:1020-1042` | `app/normalizer.py` | `SELECT pe_ratio, pb_ratio, total_mv, circ_mv FROM snapshots WHERE code='600519'` | 4个字段均非 NULL |
| 6 | **SQLite 入库 + upsert** | 建5张表 → `INSERT ... ON CONFLICT(code, date) DO UPDATE SET ...` | akshare-stock-data-fetcher `stock_zh_a_spot_em.py:48-66` (MongoDB→SQLite改造) | `app/storage.py` | `.schema snapshots` 和重复运行 fetch_snapshot 不会产生重复行 | 重复 upsert 后 `COUNT(*)` 不变 |
| 7 | **字段标准化** | 中文列名→英文标准列名映射表 + `safe_float`/`safe_int` 类型转换 + 市值单位统一为元 | daily_stock_analysis `base.py:40` STANDARD_COLUMNS + `realtime_types.py:34-91` safe_float | `app/normalizer.py` | `SELECT name FROM snapshots` 均为英文统一列名 | 无中文列名混入 SQLite |
| 8 | **数据质量状态** | 定义每类数据的必填字段集合 → 逐记录检查完整度 → 输出 READY/PARTIAL/NOT_READY | 无直接参考(自行设计) | `app/data_quality.py`, `scripts/audit_universe.py` | `python -m scripts.audit_universe` → `SELECT DISTINCT status FROM data_quality` | 8只股票各有质量状态，缺失字段被标注 |

### 第一轮的 5 个文件（按创建顺序）

```
scripts/probe_akshare.py     ← 最先创建，验证接口可用性
app/akshare_provider.py      ← 依赖 probe 确认的字段名
app/storage.py               ← 依赖 provider 的数据结构
app/normalizer.py            ← 依赖 storage 的表结构
app/data_quality.py          ← 依赖 normalizer 标准化后的数据
scripts/fetch_snapshot.py    ← 依赖 provider + storage
scripts/fetch_kline.py       ← 依赖 provider + storage
scripts/audit_universe.py    ← 依赖 storage + normalizer + data_quality
app/report_builder.py        ← 依赖以上全部
```

---

## 4. 第一轮暂不满足但要保留接口的需求

### 4.1 财务指标(ROE/EPS/毛利率/净利率/资产负债率/营收/净利润/现金流)

**为什么第一轮不做**：
- 具体接口字段名和单位未经 probe 确认
- 报告期格式不明(是季度?年度?YYYYQ1?)
- 不同数据源(新浪/同花顺/东财)返回的单位可能不一致
- 第一轮先把行情数据链路跑通，财务作为第二轮增量

**是否需要预留数据表**：
- **是**。已在 DDL 中包含 `financials` 表，空表就绪
- `normalizer.py` 预留 `normalize_financial(df, source)` 函数签名
- `storage.py` 预留 `upsert_financials(df)` 函数签名

**第二轮怎么做**：
1. `scripts/probe_akshare.py` 增加财务接口探测
2. 补充 `field_mapping.md` 中的财务字段对照表
3. `scripts/fetch_financials.py` 调用 `stock_financial_analysis_indicator_em()`
4. 在 `data_quality.py` 中增加财务数据的必填字段规则

**验证风险**：
- 财务指标的单位可能是百分比/小数混合，字段名可能是中文简称
- 港股财务接口 `stock_financial_hk_analysis_indicator_em()` 字段名可能与A股不兼容

### 4.2 新闻/公告

**为什么第一轮不做**：
- `stock_news_em(symbol)` 的返回字段未经 probe 确认
- 不知道是否包含全文还是仅标题+链接
- 新闻接口请求频率限制未知
- 8只股票×每日新闻量可能很小，验证价值有限

**是否需要预留数据表**：
- **是**。第二轮增加 `news` 和 `announcements` 表
- 字段设计: `code, date, title, summary, url, source, fetched_at`

**第二轮怎么做**：
1. `scripts/probe_akshare.py` 增加新闻/公告接口探测
2. 确认 `stock_news_em(symbol)` 和 `stock_individual_notice_report()` 返回字段
3. 在 `report_builder.py` 的 Markdown 报告中增加"近期新闻"小节

### 4.3 研报

**为什么第一轮不做**：
- `stock_research_report_em(symbol)` 返回的是评级+目标价摘要，不是传统研报全文
- 东财研报接口可能只覆盖部分券商
- 研报更适合在第三轮与 AI 报告一起引入

**第三轮怎么做**：
1. probe 确认研报接口返回字段
2. 在 `ai_report.py` 的 prompt 中将研报数据作为输入参考
3. 借鉴 FinRobot 的研报章节结构作为 AI 报告的输出框架

### 4.4 AI 研究观察报告

**为什么第一轮不做**：
- 需要额外的 LLM API key 配置
- 需要行情+财务数据先到位才有分析素材
- prompt 模板需要根据实际数据格式调整

**是否需要在第一轮预留**：
- `app/ai_report.py` 文件可以先创建空壳(函数签名+docstring)
- `config.py` 预留 `LLM_API_KEY` 和 `LLM_BASE_URL` 配置项
- 不要在第一轮引入 `openai` 依赖

### 4.5 股息率

**为什么第一轮不做**：
- 四个参考项目均未直接使用股息率字段
- 需要通过 `stock_history_dividend()` 获取历史分红再进行计算
- 股息率 = 每股分红 / 最新价，需要两年数据才准确

**第二轮怎么做**：
1. probe 确认 `stock_history_dividend()` 是否返回每股分红金额
2. 在 `indicators.py` 中增加 `calc_dividend_yield(code, price)` 函数

---

## 5. 明确不能满足或不该做的需求

| 需求 | 判定 | 原因 | 如果强行做的后果 |
|---|---|---|---|
| **全市场高频采集** | DO_NOT_DO | 5000+只×多粒度=东财封IP。akshare-stock-data-fetcher 用32进程+代理池才勉强跑全市场 | AKShare 接口被封，小池验证也做不了 |
| **MongoDB** | DO_NOT_DO | 验证仓 SQLite 足够，MongoDB 增加运维依赖。fetcher 使用 MongoDB 是因为全市场采集需要高并发写入 | 增加项目复杂度，阻碍迁移回清数智算 |
| **WebSocket 实时行情** | DO_NOT_DO | AKShare 是 HTTP 轮询库，底层不支持 WebSocket。要 WebSocket 需换数据源(如 Longbridge/交易所直连) | 架构错误，无法实现 |
| **多档盘口/Level-2** | DO_NOT_DO | 需要 Level-2 数据源(付费)，AKShare 不提供盘口深度 | 需要切换数据源，验证范围失控 |
| **自动交易/下单** | DO_NOT_DO | 法律风险，验证仓不涉及交易 | 法律+合规风险 |
| **FinRobot 8-Agent 研报** | DO_NOT_DO | 依赖 AutoGen + OpenAI API + FMP API($) + Finnhub API($) + WeasyPrint/ReportLab | 依赖链过长，全付费API，面向美股 |
| **多模型路由(litellm)** | DO_NOT_DO | 验证仓一个 DeepSeek 兼容接口足够。daily_stock_analysis 的多模型路由是为生产环境多用户场景设计的 | 过度设计，增加配置复杂度 |
| **飞书/钉钉/Discord 推送矩阵** | DO_NOT_DO | 需要应用注册、公网域名/WebSocket、运维。daily_stock_analysis 的 13 渠道推送是生产级功能 | 增加了不必要的外部依赖 |
| **PDF 导出** | DO_NOT_DO | 需要 WeasyPrint(Cairo/Pango 系统库)或 ReportLab(复杂布局)。Markdown 更轻量且易于版本管理 | 增加系统依赖，Markdown 已满足验证需求 |
| **React/Next.js 前端** | DO_NOT_DO | daily_stock_analysis 的 `apps/dsa-web/` 是完整的 SPA 应用，有 10+ 页面、Zustand 状态管理、Typed API 层 | 过度设计，第一轮不需要前端。第二轮最多 Flask 单页 |
| **北交所/科创板特殊处理** | DO_NOT_DO | 验证仓的8只股票不涉及，daily_stock_analysis 的 `is_bse_code()`/`is_kc_cy_stock()` 仅当需要涨跌停板计算时才需要 | 增加不必要的代码分支 |
| **ETF/可转债/期货** | DO_NOT_DO | 验证仓聚焦A股+港股普通股，不同品种的数据模型和接口完全不同 | 验证范围失控 |

---

## 6. 字段级可满足情况

### 行情字段（来自快照接口）

| 字段 | 标准列名 | 来源接口 | 是否能直接获得 | 是否需要计算 | 单位风险 | 是否第一轮入库 |
|---|---|---|---|---|---|---|
| 最新价 | `price` | `stock_zh_a_spot_em()` → `最新价` | ✅ 直接 | ✗ | 元，无风险 | ✅ 是 |
| 涨跌幅 | `change_pct` | `stock_zh_a_spot_em()` → `涨跌幅` | ✅ 直接 | ✗ | 百分比(%)，无风险 | ✅ 是 |
| 成交量 | `volume` | `stock_zh_a_spot_em()` → `成交量` | ✅ 直接 | ✗ | 股(手?)，需 probe 确认 | ✅ 是 |
| 成交额 | `amount` | `stock_zh_a_spot_em()` → `成交额` | ✅ 直接 | ✗ | 元，无风险(东财返回元) | ✅ 是 |
| 市盈率 | `pe_ratio` | `stock_zh_a_spot_em()` → `市盈率-动态` | ✅ 直接 | ✗ | 倍数，无风险 | ✅ 是 |
| 市净率 | `pb_ratio` | `stock_zh_a_spot_em()` → `市净率` | ✅ 直接 | ✗ | 倍数，无风险 | ✅ 是 |
| 总市值 | `total_mv` | `stock_zh_a_spot_em()` → `总市值` | ✅ 直接 | ✗ | ⚠️ 需确认是元还是亿元。daily_stock_analysis 源码中 `safe_float(row.get('总市值'))` 直接取值，未做单位转换，说明东财返回的是元 | ✅ 是 |
| 流通市值 | `circ_mv` | `stock_zh_a_spot_em()` → `流通市值` | ✅ 直接 | ✗ | ⚠️ 同上，需 probe 确认 | ✅ 是 |
| 换手率 | `turnover_rate` | `stock_zh_a_spot_em()` → `换手率` | ✅ 直接 | ✗ | 百分比(%)，无风险 | ✅ 是 |
| 量比 | `volume_ratio` | `stock_zh_a_spot_em()` → `量比` | ✅ 直接 | ✗ | 倍数，无风险 | ✅ 是 |

### 财务字段（来自财务接口，第二轮）

| 字段 | 标准列名 | 来源接口 | 是否能直接获得 | 是否需要计算 | 单位风险 | 是否第一轮入库 |
|---|---|---|---|---|---|---|
| 股息率 | `dividend_yield` | `stock_history_dividend()` | ❌ 不能直接获得 | ✅ 需要: 每股分红/最新价 | ⚠️ 百分比，需自行计算 | ❌ 否 |
| ROE | `roe` | `stock_financial_analysis_indicator_em()` | ⚠️ 待 probe 确认 | ✗ | ⚠️ 待确认是百分比还是小数 | ❌ 否(第二轮) |
| EPS | `eps` | `stock_financial_analysis_indicator_em()` | ⚠️ 待 probe 确认 | ✗ | ⚠️ 待确认单位(元?) | ❌ 否(第二轮) |
| 毛利率 | `gross_margin` | `stock_financial_analysis_indicator_em()` 或财报自行计算 | ⚠️ 待 probe 确认 | 可能需要: (收入-成本)/收入 | ⚠️ 百分比 | ❌ 否(第二轮) |
| 净利率 | `net_margin` | 同上 | ⚠️ 待 probe 确认 | 可能需要: 净利润/收入 | ⚠️ 百分比 | ❌ 否(第二轮) |
| 资产负债率 | `debt_ratio` | `stock_financial_analysis_indicator_em()` | ⚠️ 待 probe 确认 | ✗ | ⚠️ 百分比 | ❌ 否(第二轮) |
| 营业总收入 | `revenue` | `stock_financial_report_sina()` 或 `stock_financial_analysis_indicator_em()` | ⚠️ 待 probe 确认 | ✗ | ⚠️ 可能是万元/亿元，需 probe | ❌ 否(第二轮) |
| 净利润 | `net_profit` | 同上 | ⚠️ 待 probe 确认 | ✗ | ⚠️ 单位待确认 | ❌ 否(第二轮) |
| 经营现金流 | `operating_cf` | 同上(现金流量表) | ⚠️ 待 probe 确认 | ✗ | ⚠️ 单位待确认 | ❌ 否(第二轮) |
| 自由现金流 | `free_cf` | — | ❌ 不能直接获得 | ✅ 需要: 经营现金流 - 资本支出 | ⚠️ 需两个字段相减 | ❌ 否(第三轮) |

> **关键发现**: 行情字段(10个)全部可以直接从快照接口获得，其中 8 个第一轮入库。财务字段(10个)全部需要 probe 确认字段名和单位，仅股息率和自由现金流需要额外计算。

---

## 7. 数据质量规则设计

### 7.1 状态定义

| 状态 | 含义 | 判断逻辑 |
|---|---|---|
| **READY** | 数据完整，可直接用于分析和报告 | 所有"必填字段"非 NULL 且数据新鲜度在阈值内 |
| **PARTIAL** | 部分数据可用，存在某些缺失但核心字段有值 | 核心字段(price/close)有值，但部分扩展字段缺失 |
| **NOT_READY** | 数据不可用，核心字段缺失或数据过期 | 核心字段无值，或数据过期超过阈值 |

### 7.2 快照数据质量规则

```
类型: snapshot
核心必填字段: [price, change_pct]
扩展必填字段: [volume, amount, pe_ratio, pb_ratio, total_mv, circ_mv]
新鲜度阈值: 1个交易日(当日快照当日有效)

READY: 核心字段全有 AND 扩展字段全有 AND 数据日期 = 最近交易日
PARTIAL: 核心字段全有 AND (扩展字段有缺失 OR 数据日期 != 最近交易日)
NOT_READY: 核心字段缺失
```

### 7.3 K线数据质量规则

```
类型: kline_daily
核心必填字段: [open, high, low, close, volume]
扩展必填字段: [amount, pct_chg]
新鲜度阈值: 最近3个交易日内有数据
最少条数(120天周期): >= 60条

READY: 核心字段全有 AND 条数 >= 60 AND 最近数据日期在3个交易日内
PARTIAL: 核心字段全有 AND (条数 < 60 OR 最近数据日期超过3个交易日)
NOT_READY: 核心字段缺失 OR 条数 = 0
```

### 7.4 财务数据质量规则（第二轮启用）

```
类型: financials
核心必填字段: [roe, eps, net_profit, revenue]
扩展必填字段: [gross_margin, net_margin, debt_ratio, operating_cf]
新鲜度阈值: 最近4个季度内有数据

READY: 核心字段全有 AND 扩展字段全有 AND 报告期在最近4个季度内
PARTIAL: 核心字段全有 AND (扩展字段有缺失 OR 报告期超过4个季度)
NOT_READY: 核心字段缺失
```

### 7.5 异常值检测规则（general）

```
- price <= 0 → NOT_READY(退市或数据错误)
- change_pct > 20 AND 非科创板/创业板 → 人工复核(可能是涨停或数据异常)
- pe_ratio < 0 AND pe_ratio IS NOT NULL → 标记在 notes 中(公司亏损)
- total_mv = circ_mv → 标记(全流通，非异常但不常见)
- volume = 0 AND amount = 0 → 可能是停牌，标记 PARTIAL
```

### 7.6 实现方式

`data_quality.py` 的核心函数：

```python
REQUIRED_FIELDS = {
    'snapshot': {
        'core': ['price', 'change_pct'],
        'extended': ['volume', 'amount', 'pe_ratio', 'pb_ratio', 'total_mv', 'circ_mv'],
    },
    'kline_daily': {
        'core': ['open', 'high', 'low', 'close', 'volume'],
        'extended': ['amount', 'pct_chg'],
    },
}

def assess_quality(code: str, data_type: str, date: str) -> tuple[str, list[str]]:
    """
    返回 (status, missing_fields)
    status ∈ {'READY', 'PARTIAL', 'NOT_READY'}
    """
```

---

## 8. 第一轮实施边界

### ✅ 允许

| 项 | 说明 |
|---|---|
| 小股票池(5 A股 + 3 港股) | `data/watchlist.json` 静态配置 |
| AKShare probe(9个接口) | 仅打印 columns + head(3)，不做全量拉取 |
| SQLite 单文件数据库 | `data/qszs.db`，5张表 |
| 快照数据采集 | `ak.stock_zh_a_spot_em()` + `ak.stock_hk_spot_em()` |
| 日K线采集(120天) | `ak.stock_zh_a_hist()` + `ak.stock_hk_hist()` |
| 字段标准化 | 中文→英文映射 + safe_float/safe_int |
| 数据质量评估 | READY/PARTIAL/NOT_READY + missing_fields |
| Markdown 本地报告 | `reports/daily/<code>_<date>.md` |
| retry + timeout + sleep | tenacity + timeout=10s + random sleep 1-3s |
| 交易日判断 | 非交易日跳过采集 |
| 失败日志 | `fetch_log` 表记录每次采集结果 |
| 数据来源标注 | 每条记录标注 `source`(akshare_em/akshare_sina) |

### ❌ 禁止（第一轮绝对不做）

| 项 | 原因 |
|---|---|
| 全市场采集(>5000只) | 触发反爬 |
| 分钟线/分时线 | 数据量大，验证仓不需要 |
| 新闻/公告/研报深度接入 | 接口未 probe |
| 财务指标采集 | 接口未 probe |
| AI Agent / LLM 调用 | 需额外 API key |
| 任何 Web 前端 | 第一轮不需要 UI |
| 飞书/钉钉/Discord 推送 | 不需要远程推送 |
| MongoDB | SQLite 足够 |
| WebSocket | AKShare 不支持 |
| 从参考项目直接复制代码 | 只借鉴逻辑，自己写 |
| 多线程/多进程 | 8只股票串行足够 |

---

## 9. Go / No-Go 判断

### ✅ 建议进入 qszs-akshare-lab 第一轮代码实现

**理由**：
1. 核心数据链路(AKShare→SQLite→标准化→质量评估→Markdown报告)四个参考项目均有充分源码证据支撑
2. 无原理性阻塞点。财务字段不确定的问题可以通过 probe 在第一轮开始时解决
3. 即使 probe 发现某些接口不可用，8只股票的小池范围也允许快速调整方案
4. 第一轮5个任务(probe/provider+storage/kline/normalizer+quality/report)相互独立，可以渐进式验证

### 第一轮具体做哪 5 个文件的创建顺序

```
第1步: scripts/probe_akshare.py        ← 验证9个接口的字段名和数据格式
第2步: app/akshare_provider.py         ← 封装接口 + retry/sleep/交易日判断
第3步: app/storage.py                  ← SQLite 建表 + upsert
第4步: scripts/fetch_snapshot.py       ← 快照采集(依赖2+3)
第5步: scripts/fetch_kline.py          ← K线采集(依赖2+3)
       ... probe 结果确认后 ...
第6步: app/normalizer.py               ← 字段映射 + 单位标准化(依赖 probe 结果)
第7步: app/data_quality.py             ← 质量评估(依赖 normalizer)
第8步: scripts/audit_universe.py       ← 全池质量审计(依赖6+7)
第9步: app/report_builder.py           ← Markdown 报告(依赖以上全部)
```

实际是 **9 个文件**，但分组为 5 个逻辑任务：
1. probe_akshare.py (探测)
2. akshare_provider.py + storage.py (采集+存储)
3. fetch_snapshot.py + fetch_kline.py (拉数据)
4. normalizer.py + data_quality.py + audit_universe.py (标准化+质量)
5. report_builder.py (报告)

### 哪些接口必须先 probe？

**必须在写任何业务代码前 probe 的接口（按优先级）**：

| 优先级 | 接口 | 确认内容 |
|---|---|---|
| 🔴 P0 | `ak.stock_zh_a_spot_em()` | columns 列表、PE/PB/市值字段名、总市值的单位 |
| 🔴 P0 | `ak.stock_hk_spot_em()` | columns 列表、港股代码格式、字段名是否和A股一致 |
| 🔴 P0 | `ak.stock_zh_a_hist('600519')` | columns 列表、复权参数效果 |
| 🔴 P0 | `ak.stock_hk_hist('00700')` | columns 列表、代码5位数字格式 |
| 🟡 P1 | `ak.tool_trade_date_hist_sina()` | 返回的日期格式、是否包含未来日期 |
| 🟡 P1 | `ak.stock_financial_analysis_indicator_em()` | 字段名、单位 |
| 🟢 P2 | `ak.stock_news_em('600519')` | 字段名、是否返回全文 |
| 🟢 P2 | `ak.stock_hk_spot()` | 新浪备源字段(港股东财失败时备用) |
| 🟢 P2 | `ak.stock_research_report_em('600519')` | 字段名 |

**P0 接口如果 probe 失败，第一轮无法启动。必须解决问题后才能继续。**

### 第一轮完成后如何判断成功？

**验收清单（9 项全部通过才算成功）**：

- [ ] `python -m scripts.probe_akshare` → 9个接口 colums + head(3) 输出到 `data/probes/`
- [ ] `python -m scripts.fetch_snapshot` → `SELECT COUNT(*) FROM snapshots` = 8
- [ ] `python -m scripts.fetch_kline` → 每只股票 K线 >= 60条(A股) 或 >= 40条(港股)
- [ ] 重复运行 fetch_snapshot + fetch_kline → upsert 去重生效，无重复行
- [ ] `python -m scripts.audit_universe` → 8只股票各有快照+K线质量状态
- [ ] `SELECT DISTINCT status FROM data_quality` → 至少出现 READY 和 PARTIAL 两种状态
- [ ] 非交易日运行 fetch_snapshot → 输出"今天不是交易日"且不报错退出
- [ ] `python -m app.main report 600519` → `reports/daily/600519_<date>.md` 包含快照表+K线表+质量标签
- [ ] `data/qszs.db` 文件存在，`.tables` 包含 snapshots, kline_daily, data_quality, fetch_log

---

> **最终结论**: **Go**。条件——先跑 `probe_akshare.py` 确认 P0 接口可用，再开始写业务代码。
