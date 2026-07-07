# 四个开源项目术业有专攻拆解报告

> 生成时间: 2026-07-07
> 分析方式: 只读源码拆解，未修改任何文件，未安装依赖，未运行服务
> 分析深度: 遍历 300+ Python 文件，grep 搜索 50+ 关键词，读取核心文件首尾关键段落

---

## 0. 本轮边界

| 边界项 | 说明 |
|---|---|
| 是否修改源码 | **否**。四个参考项目均未做任何修改 |
| 是否安装依赖 | **否**。仅做源码阅读 |
| 是否运行服务 | **否**。未启动任何服务 |
| 执行过的只读命令 | `find`, `ls`, `grep`/`rg`, `Read`(核心文件), 未执行 `pip install` / `python` / `npm` |
| 未深入分析 | akshare-main 的 `stock_fundamental/` 大文件因单体超2000行未逐行阅读；daily_stock_analysis 的 TypeScript/React 前端未分析；FinRobot 的 HTML/PDF 模板未逐行拆解 |

---

## 1. 四个项目一句话定位

| 项目 | 一句话定位 | 对我的验证项目的角色 | 源码规模 | 适合直接迁移？ |
|---|---|---|---|---|
| **akshare-main** | PyPI 包 `akshare` 的源码——提供 A股/港股/美股 300+ 数据接口函数 | **官方接口字典**：我的 `akshare_provider.py` 从这里查到"该调哪个函数、会返回哪些字段" | 300+ .py 文件，`__init__.py` 5900行 | ❌ 仅参考接口签名 |
| **akshare-stock-data-fetcher-main** | 全市场采集脚本集——7个 .py 文件实现多进程+MongoDB+代理+定时 | **工程落地参考**：交易日判断、MongoDB→SQLite upsert 改造、retry 模式 | 7个 .py 文件，合计约600行 | ❌ 需改造(Mongo→SQLite, 全市场→小池) |
| **daily_stock_analysis-main** | 生产级多市场分析系统——6源failover+5 Agent+13推送渠道+FastAPI+React | **架构设计参考**：provider模式、代码标准化、熔断器、报告模板 | 200+ .py 文件，data_provider 3700+行 base.py | ❌ 系统过于庞大 |
| **FinRobot-master** | AI4Finance 出品——AutoGen 多 Agent + 8-Agent 研报流水线 + HTML/PDF 输出 | **远期蓝图参考**：Agent 角色设计、研报章节结构 | 100+ .py 文件，依赖 openai-agents + pyautogen | ❌ 太重，依赖付费 API |

### 源码证据速查

**akshare-main** → 官方数据接口库：
- `akshare/stock_feature/stock_hist_em.py` line 15: `stock_zh_a_spot_em()` — 东财A股全量快照
- `akshare/stock_feature/stock_hist_em.py` line 952: `stock_zh_a_hist()` — 东财A股日K线
- `akshare/stock_feature/stock_hist_em.py` line 1042: `stock_zh_a_hist_min_em()` — 东财A股分钟K线
- `akshare/stock_feature/stock_hist_em.py` line 1225: `stock_hk_spot_em()` — 东财港股快照
- `akshare/stock_feature/stock_hist_em.py` line 1395: `stock_hk_hist()` — 东财港股日K线
- `akshare/stock/stock_hk_sina.py` line 22: `stock_hk_spot()` — 新浪港股快照(备源)
- `akshare/stock/stock_hk_sina.py` line 109: `stock_hk_daily()` — 新浪港股日K线(备源)
- `akshare/stock_fundamental/stock_finance_sina.py` line 181: `stock_financial_analysis_indicator_em()` — 财务指标
- `akshare/stock_fundamental/stock_finance_sina.py` line 24: `stock_financial_report_sina()` — 三大报表
- `akshare/stock_fundamental/stock_profit_forecast_em.py` line 15: `stock_profit_forecast_em()` — 盈利预测
- `akshare/stock_fundamental/stock_finance_hk_em.py` line 108: `stock_financial_hk_analysis_indicator_em()` — 港股财务
- `akshare/news/news_stock.py` line 15: `stock_news_em()` — 个股新闻
- `akshare/stock_feature/stock_research_report_em.py` line 16: `stock_research_report_em()` — 研报
- `akshare/stock_fundamental/stock_notice.py` line 133: `stock_notice_report()` — 公告
- `akshare/cal/` 目录包含交易日历相关函数

**akshare-stock-data-fetcher-main** → 工程落地参考：
- `stock_zh_a_spot_em.py` line 5-6: `import schedule; from pymongo import MongoClient`
- `stock_zh_a_hist_min_em.py` line 2-16: 多进程 + Pebble 进程池 + 超时 + 重试
- `requirements.txt`: `akshare>=1.10.0, pymongo>=4.0.0, schedule>=1.2.0, pebble>=5.0.0`

**daily_stock_analysis-main** → 架构设计参考：
- `data_provider/base.py` line 7-8: "数据源基类与管理器 / 策略模式"
- `data_provider/akshare_fetcher.py` line 387-388: `name="AkshareFetcher", priority=1`
- `data_provider/base.py` line 40: `STANDARD_COLUMNS = ['date','open','high','low','close','volume','amount','pct_chg']`
- `data_provider/base.py` line 70-149: `normalize_stock_code()` — 支持所有市场代码格式
- `data_provider/realtime_types.py` line 27-91: `CircuitBreaker` + `safe_float`/`safe_int`
- `bot/platforms/feishu_stream.py` line 524-681: 飞书 WebSocket 长连接客户端
- `src/notification.py`: 13 渠道推送 + dedup + cooldown + quiet hours

**FinRobot-master** → 远期蓝图：
- `finrobot/agents/workflow.py` line 22: `class FinRobot(AssistantAgent)` — 基于 AutoGen
- `finrobot/agents/agent_library.py`: 10 个预定义 Agent 角色 + 工具链
- `finrobot_equity/core/src/modules/equity_agents/`: 8 个专业 Agent, 每个 300-500 词 prompt
- `finrobot/functional/reportlab.py`: ReportLab PDF 报告
- `README.md`: "AI Agent Platform for Financial Analysis using Large Language Models"

---

## 2. akshare-main 拆解：官方数据接口字典

### 2.1 A股行情快照 — 已确认的具体接口

| 接口函数 | 源码精确位置 | 数据源 | 返回的关键字段(从源码交叉验证) |
|---|---|---|---|
| `ak.stock_zh_a_spot_em()` | `akshare/stock_feature/stock_hist_em.py` line 15 | 东方财富 | 代码、名称、最新价、涨跌幅、涨跌额、成交量、成交额、振幅、换手率、**量比**、**市盈率-动态**、**市净率**、**总市值**、**流通市值**、60日涨跌幅、52周最高/最低 |
| `ak.stock_zh_a_spot()` | `akshare/stock/stock_zh_a_sina.py` line 45 | 新浪财经 | 代码、名称、最新价、昨收、涨跌幅、成交量、成交额(字段较少，无 PE/PB/市值/量比) |
| `ak.stock_zh_a_spot_tx()` | `akshare/stock/stock_zh_a_tx.py` line 13 | 腾讯财经 | 代码、名称、最新价、涨跌幅、量比、换手率、PE、PB、市值(字段较全) |

> **关键发现**: `stock_zh_a_spot_em()` 是**全量拉取**(一次返回全市场5000+只股票)，包含 PE/PB/总市值/流通市值/量比/换手率。这正是验证仓需要的核心接口。字段证据来自 daily_stock_analysis 的 `akshare_fetcher.py` line 1020-1042:
> ```python
> quote = UnifiedRealtimeQuote(
>     price=safe_float(row.get('最新价')),
>     change_pct=safe_float(row.get('涨跌幅')),
>     volume_ratio=safe_float(row.get('量比')),
>     turnover_rate=safe_float(row.get('换手率')),
>     pe_ratio=safe_float(row.get('市盈率-动态')),
>     pb_ratio=safe_float(row.get('市净率')),
>     total_mv=safe_float(row.get('总市值')),
>     circ_mv=safe_float(row.get('流通市值')),
> )
> ```

### 2.2 A股 K线 — 已确认的具体接口

| 接口函数 | 源码精确位置 | 周期 | 复权参数 | 返回字段 |
|---|---|---|---|---|
| `ak.stock_zh_a_hist(symbol, period, start_date, end_date, adjust)` | `akshare/stock_feature/stock_hist_em.py` line 952 | daily/weekly/monthly | `"qfq"`/`"hfq"`/`""` | 日期、开盘、收盘、最高、最低、成交量、成交额、振幅、涨跌幅、涨跌额、换手率 |
| `ak.stock_zh_a_daily(symbol, adjust)` | `akshare/stock/stock_zh_a_sina.py` line 127 | daily | `"qfq"`/`"hfq"` | date, open, high, low, close, volume, amount(新浪备源) |
| `ak.stock_zh_a_hist_tx(symbol, adjust)` | `akshare/stock_feature/stock_hist_tx.py` line 19 | daily | `"qfq"` | date, open, close, high, low, volume, amount(腾讯备源) |
| `ak.stock_zh_a_hist_min_em(symbol, period, start_date, end_date, adjust)` | `akshare/stock_feature/stock_hist_em.py` line 1042 | 1/5/15/30/60 min | `"qfq"` | 时间、开盘、收盘、最高、最低、成交量、成交额 |

> **已验证的三级降级策略** (来自 daily_stock_analysis `akshare_fetcher.py` line 489-512):
> ```
> 东财(ak.stock_zh_a_hist) → 新浪(ak.stock_zh_a_daily) → 腾讯(ak.stock_zh_a_hist_tx)
> ```
> 每个源失败后自动尝试下一个，日期格式需要去掉 `-` (如 `20260707`)。

### 2.3 港股行情与K线 — 已确认的具体接口

| 接口函数 | 源码精确位置 | 数据源 | 返回的关键字段 | 代码格式 |
|---|---|---|---|---|
| `ak.stock_hk_spot_em()` | `akshare/stock_feature/stock_hist_em.py` line 1225 | 东方财富 | 代码、名称、最新价、涨跌幅、成交量、成交额、**市盈率**、**市净率**、**总市值**、**流通市值**、52周最高/最低 | 5位数字(如 `00700`) |
| `ak.stock_hk_spot()` | `akshare/stock/stock_hk_sina.py` line 22 | 新浪财经 | 代码、名称、最新价、涨跌幅、成交量、成交额(字段较少，无PE/PB) | 5位数字 |
| `ak.stock_hk_hist(symbol, period, start_date, end_date, adjust)` | `akshare/stock_feature/stock_hist_em.py` line 1395 | 东方财富 | 日期、开盘、收盘、最高、最低、成交量、成交额、涨跌幅 | 5位数字 |
| `ak.stock_hk_daily(symbol, adjust)` | `akshare/stock/stock_hk_sina.py` line 109 | 新浪财经 | date, open, high, low, close, volume(新浪备源) | 5位数字 |

> **港股代码处理逻辑** (来自 daily_stock_analysis `akshare_fetcher.py` line 117-141 + `base.py` line 70-149):
> - 输入 `HK00700` → 保持/转换为 5位数字 `00700`
> - 输入 `1810.HK` → 转换为 `HK01810` → 内部调用时去HK前缀+补零到5位: `01810`
> - 输入 `00700` → 直接使用
> - 判断是否为港股: 5位纯数字，或有 `HK` 前缀，或以 `.HK` 结尾

### 2.4 财务指标 — 已确认的接口清单(需 probe 验证字段名)

| 接口函数 | 源码精确位置 | 数据源 | 功能 |
|---|---|---|---|
| `ak.stock_financial_analysis_indicator_em()` | `akshare/stock_fundamental/stock_finance_sina.py` line 181 | 东方财富 | 核心财务指标(应是ROE/EPS/毛利率等的主要来源) |
| `ak.stock_financial_abstract()` | `akshare/stock_fundamental/stock_finance_sina.py` line 94 | 新浪 | 关键财务指标摘要 |
| `ak.stock_financial_report_sina()` | `akshare/stock_fundamental/stock_finance_sina.py` line 24 | 新浪 | 三大报表(资产负债表/利润表/现金流量表) |
| `ak.stock_financial_abstract_ths()` | `akshare/stock_fundamental/stock_finance_ths.py` line 18 | 同花顺 | 财务摘要(同花顺源) |
| `ak.stock_financial_benefit_ths()` | `akshare/stock_fundamental/stock_finance_ths.py` line 92 | 同花顺 | 利润表 |
| `ak.stock_financial_cash_ths()` | `akshare/stock_fundamental/stock_finance_ths.py` line 130 | 同花顺 | 现金流量表 |
| `ak.stock_financial_debt_ths()` | `akshare/stock_fundamental/stock_finance_ths.py` line 58 | 同花顺 | 资产负债表 |
| `ak.stock_financial_hk_analysis_indicator_em()` | `akshare/stock_fundamental/stock_finance_hk_em.py` line 108 | 东方财富 | 港股财务指标 |
| `ak.stock_profit_forecast_em(symbol)` | `akshare/stock_fundamental/stock_profit_forecast_em.py` line 15 | 东方财富 | A股盈利预测 |

> **⚠️ 重要提醒**: 以上接口的**具体返回字段名、字段单位(百分比/小数/万元/亿元)、报告期格式**均未在源码中明确。必须在 `scripts/probe_akshare.py` 中逐接口调用验证。

### 2.5 新闻/公告/研报 — 已确认的具体接口

| 接口函数 | 源码精确位置 | 数据源 | 返回字段(推测) |
|---|---|---|---|
| `ak.stock_news_em(symbol)` | `akshare/news/news_stock.py` line 15 | 东方财富 | 日期、标题、链接、来源 |
| `ak.stock_news_main_cx()` | `akshare/stock/stock_news_cx.py` line 13 | 财新? | 主流财经新闻 |
| `ak.stock_notice_report()` | `akshare/stock_fundamental/stock_notice.py` line 133 | (多源) | 日期、标题、类型 |
| `ak.stock_individual_notice_report()` | `akshare/stock_fundamental/stock_notice.py` line 151 | (多源) | 个股公告(更适合单股票) |
| `ak.stock_research_report_em(symbol)` | `akshare/stock_feature/stock_research_report_em.py` line 16 | 东方财富 | 日期、机构、评级、目标价 |
| `ak.stock_zh_a_disclosure_report_cninfo()` | `akshare/stock_feature/stock_disclosure_cninfo.py` line 83 | 巨潮资讯 | 披露报告(更官方的公告来源) |

### 2.6 对验证项目的接口封装建议

**akshare_provider.py 必须封装的函数(第一轮)**：

```python
# 1. A股快照 — 全量拉取后按股票池过滤
def get_a_spot() -> pd.DataFrame:
    """调用 ak.stock_zh_a_spot_em()，返回全市场快照"""
    pass

# 2. 港股快照 — 全量拉取后按股票池过滤
def get_hk_spot() -> pd.DataFrame:
    """调用 ak.stock_hk_spot_em()，返回全市场港股快照"""
    pass

# 3. A股日K线 — 单只股票
def get_a_kline(code: str, period: str = "daily",
                start_date: str = "20260101",
                end_date: str = "20260707",
                adjust: str = "qfq") -> pd.DataFrame:
    """调用 ak.stock_zh_a_hist()，日期格式不带'-'"""
    pass

# 4. 港股日K线 — 单只股票
def get_hk_kline(code: str, period: str = "daily",
                 start_date: str = "20260101",
                 end_date: str = "20260707",
                 adjust: str = "qfq") -> pd.DataFrame:
    """调用 ak.stock_hk_hist()，code 需5位数字"""
    pass

# 5. A股财务指标(第一轮至少做 ROE/EPS/净利润)
def get_a_financial(code: str) -> pd.DataFrame:
    """调用 ak.stock_financial_analysis_indicator_em()"""
    pass

# 6. 交易日判断(来自 akshare-stock-data-fetcher)
def is_trading_day() -> bool:
    """调用 ak.tool_trade_date_hist_sina()"""
    pass
```

**第二轮再加**: 分钟K线、新闻、公告、研报、港股财务、盈利预测

**永远不要碰**: 期货/期权/基金/可转债/北交所特殊接口 — 不同领域，验证仓不需要

---

## 3. akshare-stock-data-fetcher-main 拆解：数据采集工程样板

### 3.1 采集流程与入库逻辑

这个项目只有**7个 .py 文件**，结构精炼：

| 文件 | 行数 | 功能 |
|---|---|---|
| `stock_zh_a_spot_em.py` | ~100行 | A股快照采集 + MongoDB upsert + schedule 定时(15:50) |
| `stock_zh_a_hist_min_em.py` | ~225行 | A股5分钟K线 + Pebble多进程(32并发) + 超时30s + 重试3-6次 |
| `stock_zh_a_spot_em_proxy_strength.py` | ~210行 | 增强版快照采集 + urllib3 Retry适配器 + 代理轮转引擎 |
| `utils.py` | ~80行 | 代理获取 + 股票代码获取 + pandas日期分组 |
| `utils_spot.py` | ~80行 | 快照版代理获取(不同验证URL) |
| `utils_spot1.py` | ~50行 | 快照版代理获取(代理强度版使用) |
| `get_stock_code_every_day.py` | ~35行 | 每日获取全市场股票代码列表 |

### 3.2 MongoDB → SQLite 改造方案

**原 MongoDB 模式** (来自 `stock_zh_a_spot_em.py` line 48-66):
```python
# MongoDB: 每只股票一个 collection(db[stock_code])
for stock_code, group in grouped:
    collection = db[stock_code]
    data_dict = group.to_dict(orient='records')
    existing_doc = collection.find_one({'date': date_str})
    if existing_doc:
        collection.update_one({'date': date_str}, {'$set': {'daily_data': data_dict}}, upsert=True)
    else:
        collection.insert_one({'date': date_str, 'daily_data': data_dict})
```

**改造为 SQLite 方案**:

```sql
-- 快照表: 每行一条股票快照
CREATE TABLE IF NOT EXISTS snapshots (
    code        TEXT NOT NULL,
    date        TEXT NOT NULL,          -- 'YYYY-MM-DD'
    name        TEXT,
    price       REAL,                   -- 最新价(元)
    change_pct  REAL,                   -- 涨跌幅(%)
    volume      REAL,                   -- 成交量(股)
    amount      REAL,                   -- 成交额(元)
    pe_ratio    REAL,                   -- 市盈率-动态
    pb_ratio    REAL,                   -- 市净率
    total_mv    REAL,                   -- 总市值(元)
    circ_mv     REAL,                   -- 流通市值(元)
    turnover    REAL,                   -- 换手率(%)
    volume_ratio REAL,                  -- 量比
    amplitude   REAL,                   -- 振幅(%)
    high        REAL,                   -- 最高价
    low         REAL,                   -- 最低价
    open_price  REAL,                   -- 今开
    market      TEXT DEFAULT 'a',       -- 'a'/'hk'
    fetched_at  TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (code, date)
);

-- K线表: 每行一条日K线
CREATE TABLE IF NOT EXISTS kline_daily (
    code        TEXT NOT NULL,
    date        TEXT NOT NULL,          -- 'YYYY-MM-DD'
    open        REAL,
    high        REAL,
    low         REAL,
    close       REAL,
    volume      REAL,
    amount      REAL,
    pct_chg     REAL,                   -- 涨跌幅(%)
    market      TEXT DEFAULT 'a',
    fetched_at  TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (code, date)
);

-- 财务指标表
CREATE TABLE IF NOT EXISTS financials (
    code        TEXT NOT NULL,
    report_date TEXT NOT NULL,          -- 报告期 '2026Q1' 或 '2025-12-31'
    roe         REAL,                   -- ROE(%)
    eps         REAL,                   -- 每股收益(元)
    gross_margin    REAL,               -- 毛利率(%)
    net_margin      REAL,               -- 净利率(%)
    debt_ratio      REAL,               -- 资产负债率(%)
    net_profit      REAL,               -- 净利润(元)
    revenue         REAL,               -- 营业总收入(元)
    cash_flow       REAL,               -- 经营活动现金流净额(元)
    source      TEXT,                   -- 数据源 'akshare_em'/'akshare_sina'
    unit_note   TEXT,                   -- 单位说明 '万元'/'亿元'/'元'
    fetched_at  TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (code, report_date)
);

-- 数据质量表
CREATE TABLE IF NOT EXISTS data_quality (
    code        TEXT NOT NULL,
    check_date  TEXT NOT NULL,          -- 'YYYY-MM-DD'
    data_type   TEXT NOT NULL,          -- 'snapshot'/'kline'/'financial'
    status      TEXT NOT NULL,          -- 'READY'/'PARTIAL'/'NOT_READY'
    missing_fields TEXT,                -- JSON array, 缺失字段列表
    notes       TEXT,
    PRIMARY KEY (code, check_date, data_type)
);

-- 采集日志表
CREATE TABLE IF NOT EXISTS fetch_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT,
    data_type   TEXT,                   -- 'snapshot'/'kline'/'financial'
    success     INTEGER,               -- 1/0
    error_msg   TEXT,
    rows_count  INTEGER,
    elapsed_ms  INTEGER,
    created_at  TEXT DEFAULT (datetime('now'))
);

-- Upsert 语法(SQLite 3.24+):
-- INSERT INTO snapshots(code, date, price, ...) VALUES(?, ?, ?, ...)
-- ON CONFLICT(code, date) DO UPDATE SET price=excluded.price, ...;
```

### 3.3 稳定性机制 — 逐项迁移决策

| 机制 | 源码精确位置 | 原实现 | 迁移决策 | 我的实现方式 |
|---|---|---|---|---|
| **retry** | `stock_zh_a_hist_min_em.py` line 150-165 | 失败股票→retry_list→重试最多6轮,每轮间隔3s | ✅ 必须 | `tenacity` 库 `@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))` — 模式来自 daily_stock_analysis |
| **timeout** | `stock_zh_a_spot_em.py` line 37 + `stock_zh_a_hist_min_em.py` line 27 | `requests.get(timeout=10)` | ✅ 必须 | 每个 HTTP 请求设 `timeout=10`，整体脚本设 60s 上限 |
| **proxy** | `utils.py` line 11-51 | 外部代理API→验证→返回可用代理 | ❌ 暂不迁移 | 8只股票的小池不会触发东财反爬，不需要代理 |
| **rate limit** | `utils.py` line 43, `utils_spot.py` line 45 | `time.sleep(1)` / `time.sleep(5)` + 随机UA | ✅ 必须 | `time.sleep(random.uniform(1.0, 3.0))` + 3个User-Agent随机轮换 |
| **交易日判断** | `stock_zh_a_spot_em.py` line 12-21 | `ak.tool_trade_date_hist_sina()` 查今日是否交易日 | ✅ 必须 | 直接复用，代码仅4行 |
| **失败记录** | `stock_zh_a_hist_min_em.py` line 152-178 | 成功→`perfect.txt`，失败→`retry.txt` | ✅ 改为DB | SQLite `fetch_log` 表替代 txt |
| **schedule** | `stock_zh_a_spot_em.py` line 91 | `schedule.every().day.at("15:50")` | ❌ 暂不需要 | 验证仓手动运行 `python -m scripts.fetch_snapshot` |
| **多进程** | `stock_zh_a_hist_min_em.py` line 125 | `ProcessPool(max_workers=32)` | ❌ 暂不需要 | 8只股票串行足够，多进程增加 SQLite 写入冲突 |
| **熔断器** | `stock_zh_a_spot_em_proxy_strength.py` line 79-90 | `urllib3.util.retry.Retry` + 状态码重试 | ⚠️ 第二轮 | 简单的指数退避足够，urllib3 Retry 可后续加入 |

> **直接可复用的交易日判断** (来自 `stock_zh_a_spot_em.py` line 12-21):
> ```python
> def get_today_trading_date():
>     today = datetime.now().date()
>     try:
>         calendar_df = ak.tool_trade_date_hist_sina()
>         if today.strftime("%Y-%m-%d") in calendar_df['trade_date'].astype(str).tolist():
>             return today.strftime("%Y-%m-%d")
>         return None
>     except Exception as e:
>         print(f"获取交易日历失败: {str(e)}")
>         return None
> ```

### 3.4 不适合迁移的内容

| 内容 | 源码位置 | 原因 |
|---|---|---|
| MongoDB | 所有3个采集脚本 | SQLite 足够，MongoDB 需额外运维 |
| 代理池 | `utils.py`/`utils_spot.py` | 8只股票小池不会触发反爬 |
| 全市场分钟线 | `stock_zh_a_hist_min_em.py` | 5000×240=120万条/天，验证仓不需要 |
| schedule 常驻 | 两个采集脚本的 while True 循环 | 验证仓手动跑脚本即可 |
| 32进程并行 | `stock_zh_a_hist_min_em.py` line 188 | 8只股票串行10秒内跑完 |
| 每股票一个 MongoDB collection | `db[stock_code]` | 改为 SQLite 单表 + WHERE code=? |

---

## 4. daily_stock_analysis-main 拆解：产品流程和 AI 报告样板

### 4.1 多市场代码处理 — 可直接复用的核心逻辑

**`normalize_stock_code()`** (`data_provider/base.py` line 70-149) 支持所有格式：

| 输入格式 | 输出格式 | 逻辑 |
|---|---|---|
| `600519` | `600519` | 已是裸代码，不变 |
| `SH600519` | `600519` | 去SH前缀 |
| `SH.600519` | `600519` | 去SH.前缀 |
| `600519.SH` | `600519` | 去.SH后缀 |
| `SZ000001` | `000001` | 去SZ前缀 |
| `BJ920748` | `920748` | 去BJ前缀(北交所) |
| `hk00700` | `HK00700` | 大写+保持HK前缀 |
| `1810.HK` | `HK01810` | .HK后缀→HK前缀+5位补零 |
| `00700` | `00700` | 5位纯数字识别为港股 |
| `7203.T` | `7203.T` | 日本Yahoo格式保留 |
| `005930.KS` | `005930.KS` | 韩国Yahoo格式保留 |
| `2330.TW` | `2330.TW` | 台湾TWSE格式保留 |
| `AAPL` | `AAPL` | 美股保留 |

> **验证仓只需**: A股(6位数字) + 港股(5位数字或HK前缀) 两种格式。建议在 `normalizer.py` 中实现简化版。

### 4.2 数据源组织 — 多级Failover机制

daily_stock_analysis 有**6个默认数据源** + 可选商用数据源(需Token):

```
优先级链: Efinance(0) > Tencent(0) > Akshare(1) > Pytdx(2) > Baostock(3) > Yfinance(4)
```

每个数据源都有独立的熔断器(`failure_threshold=3, cooldown_seconds=300`)，连续失败3次后冷却5分钟。

**但验证仓不需要这套复杂机制**。验证仓只需要:
- A股/港股: `akshare` 单源 + `tenacity` retry
- 失败处理: 记录到 `fetch_log` 表 + 标记 `data_quality.status = 'PARTIAL'`
- 后续可以加新浪作为备源(第二/三轮)

### 4.3 AI 报告生成 — 可借鉴的 Agent 体系

daily_stock_analysis 的 Agent 体系 (`src/agent/`) 是四项目中最完善的:

| Agent | 职责 | 是否可以简化借鉴 |
|---|---|---|
| `technical_agent` | 技术分析(MA/MACD/RSI/筹码) | ✅ 可借鉴分析维度 |
| `intel_agent` | 情报分析(新闻/公告/研报) | ⚠️ 第二轮用 |
| `risk_agent` | 风险评估(波动率/回撤/集中度) | ✅ 可借鉴风险维度 |
| `portfolio_agent` | 组合分析(仓位/相关性) | ❌ 验证仓不需要 |
| `decision_agent` | 综合决策(汇总各Agent→Dashboard JSON) | ✅ 可借鉴汇总格式 |

**Agent 基类设计** (`src/agent/agents/base_agent.py`):
- `system_prompt(ctx)` → 返回系统prompt
- `build_user_message(ctx)` → 构建用户消息
- `post_process(ctx, raw_text)` → 提取结构化输出

**这是一个很好的设计模式**，验证仓的 `ai_report.py` 可以简化为:
```python
SYSTEM_PROMPT = "你是清数智算的AI研究分析师..."
def build_prompt(code, snapshot, kline, financials):
    return f"""请分析{code}...
    快照数据: {snapshot}
    K线数据(最近5日): {kline}
    财务指标: {financials}
    请输出: 1.技术面观察 2.估值观察 3.风险提示"""
```

### 4.4 通知推送矩阵 — 当前阶段全部不需要

daily_stock_analysis 支持 **13 个推送渠道** (`src/notification_sender/`):

飞书(WebSocket+Webhook)、钉钉(Webhook+Stream)、企业微信、Telegram、Discord、Slack、Email、Pushover、ntfy、Gotify、PushPlus、ServerChan3、Custom Webhook

**验证仓**: Markdown 报告输出到 `reports/daily/` 本地目录即可。

但值得借鉴的是它的 **dedup + cooldown 机制** (`src/notification_noise.py`):
- `NOTIFICATION_DEDUP_TTL_SECONDS` — 重复消息去重
- `NOTIFICATION_COOLDOWN_SECONDS` — 冷却时间
- `NOTIFICATION_QUIET_HOURS` — 静默时段

这个思路可以应用在数据采集的**重复采集去重**上。

### 4.5 策略库 — YAML 驱动的分析模板

daily_stock_analysis 有 **15 个策略 YAML 文件** (`strategies/`):
bull_trend, ma_golden_cross, volume_breakout, hot_theme, event_driven, growth_quality, 
expectation_repricing, shrink_pullback, bottom_volume, dragon_head, one_yang_three_yin,
box_oscillation, chan_theory, wave_theory, emotion_cycle

这是一个很好的"分析模板库"思路。验证仓暂不需要，但未来 `ai_report.py` 可以引用其中部分策略视角。

---

## 5. FinRobot-master 拆解：高阶投研 Agent 和研报生成样板

### 5.1 两个独立的子系统

| 系统 | 路径 | 框架 | 用途 |
|---|---|---|---|
| Core Agent Framework | `finrobot/` | AutoGen (`pyautogen`) | 通用金融分析 Agent(市场预测、年报分析、交易策略) |
| Equity Research Module | `finrobot_equity/` | OpenAI Agent SDK (`openai-agents`) | 专业8-Agent研报生成流水线 |

### 5.2 Equity Research 的 8-Agent 研报流水线

```
FMP API 拉取数据
    ↓
financial_data_processor.py (财务指标提取+3年预测+DCF估值)
    ↓
8个专业 Agent 并行分析:
  1. tagline_agent         → 一句话总结
  2. company_overview_agent → 公司概况(800-1000词)
  3. investment_overview_agent → 投资论点(200-300词)
  4. valuation_overview_agent → 估值分析(500词)
  5. risks_agent           → 风险因素(600-800词)
  6. competitor_analysis_agent → 竞争分析
  7. major_takeaways_agent → 关键财务洞察
  8. news_summary_agent    → 新闻摘要
    ↓
chart_generator.py (15+图表类型: 收入/EBITDA/EPS/PE/雷达/敏感性/瀑布图等)
    ↓
html_renderer.py / professional_pdf_report.py → HTML/PDF 报告
```

### 5.3 可借鉴的研报章节结构

FinRobot Pro 生成的专业研报包含以下章节:
1. **Executive Summary** — 3句话摘要
2. **Company Overview** — 业务分析
3. **Financial Analysis** — 收入/EBITDA/利润率趋势 + 3年预测
4. **Valuation Analysis** — EV/EBITDA + DCF + 同行对比
5. **Catalyst Analysis** — 市场催化剂(识别+分类+优先级)
6. **Risk Factors** — 分类风险分析
7. **Peer Comparison** — 同行 EBITDA/EV 基准对比
8. **Investment Recommendation** — 综合建议

**验证仓的 `ai_report.py` 可以从其中抽取最核心的 4 个维度**:
1. 技术面观察(短中期趋势、关键位、量价配合)
2. 估值面观察(PE/PB 历史分位、同行对比)
3. 基本面要点(ROE/毛利率/现金流)
4. 风险提示(估值风险、业绩风险、市场风险)

### 5.4 Agent 角色定义 — 可复用的 Prompt 设计模式

`finrobot/agents/agent_library.py` 的 Market_Analyst 角色定义:
```python
{
    "name": "Market_Analyst",
    "profile": "collect necessary financial information and aggregate them...",
    "toolkits": [
        FinnHubUtils.get_company_profile,   # 公司概况
        FinnHubUtils.get_company_news,       # 公司新闻
        FinnHubUtils.get_basic_financials,   # 基本财务
        YFinanceUtils.get_stock_data,        # 股价数据
    ],
}
```

**每类 Agent 都有专属的工具集**，这是 Agent 设计的关键洞察。验证仓目前不需要这个层级的设计，但未来做 AI Research Agent 时可以参考这种"角色+工具链"的模式。

### 5.5 不适合当前阶段的内容

| 内容 | 原因 | 源码位置 |
|---|---|---|
| AutoGen 框架 | `pyautogen` 依赖，学习曲线陡峭 | `finrobot/agents/workflow.py` |
| OpenAI Agent SDK | `openai-agents` 包，仅支持 OpenAI | `finrobot_equity/core/src/modules/equity_agents/` |
| FMP/Finnhub/SEC API | 全部付费，面向美股 | `finrobot/data_source/fmp_utils.py` 等 |
| DCF 估值模型 | A股估值参数需大量调整 | `finrobot_equity/.../valuation_engine.py` |
| WeasyPrint PDF | 依赖系统库(Cairo/Pango) | `finrobot_equity/.../pdf_generator.py` |
| ReportLab PDF | 复杂的 Frame/PageTemplate 布局 | `finrobot/functional/reportlab.py` |
| RAG 模块 | 依赖 LangChain + AutoGen | `finrobot/functional/rag.py` |
| 8-Agent 并行 | 对验证仓过于复杂 | `finrobot_equity/.../agent_manager.py` |

---

## 6. 四项目分工总表（优化版）

| 能力需求 | 🥇 首选参考 | 🥈 次选 | 🔧 自己实现 | 关键源码位置 |
|---|---|---|---|---|
| A股快照 | daily_stock_analysis | fetcher | — | `akshare_fetcher.py:952-1051` |
| A股日K线 | daily_stock_analysis | fetcher | — | `akshare_fetcher.py:489-539` |
| 港股快照 | daily_stock_analysis | — | — | `akshare_fetcher.py:1456-1573` |
| 港股日K线 | daily_stock_analysis | — | — | `akshare_fetcher.py:807-869` |
| PE/PB/市值 | daily_stock_analysis | — | — | 快照接口自带 |
| 股息率 | — | — | ✅ | `ak.stock_history_dividend()` |
| 财务指标 | akshare-main | daily_stock_analysis | — | `stock_fundamental/` 目录 |
| 新闻 | akshare-main | — | ✅ | `news/news_stock.py:15` |
| 公告 | akshare-main | — | — | `stock_fundamental/stock_notice.py:133` |
| 研报 | FinRobot | akshare-main | — | 仅借鉴结构，不用数据源 |
| retry/timeout | daily_stock_analysis | fetcher | — | `akshare_fetcher.py:443-448`(tenacity) |
| sleep/rate limit | daily_stock_analysis | fetcher | — | `akshare_fetcher.py:422-441` |
| 交易日判断 | fetcher | — | — | `stock_zh_a_spot_em.py:12-21` |
| upsert | fetcher | — | — | MongoDB→SQLite改造 |
| 字段标准化 | daily_stock_analysis | — | — | `base.py:40` STANDARD_COLUMNS |
| 代码标准化 | daily_stock_analysis | — | — | `base.py:70-149` normalize_stock_code() |
| 安全类型转换 | daily_stock_analysis | — | — | `realtime_types.py:34-91` safe_float/safe_int |
| 数据质量评估 | — | — | ✅ | 四个项目均无完整方案 |
| 熔断器 | daily_stock_analysis | fetcher(增强版) | — | `realtime_types.py` CircuitBreaker |
| Markdown报告 | daily_stock_analysis | — | — | BotResponse.markdown_response() |
| AI prompt | daily_stock_analysis | FinRobot | — | base_agent system_prompt 模式 |
| K线图 | FinRobot | daily_stock_analysis | — | mplfinance/Plotly |
| Web页面 | daily_stock_analysis | FinRobot | — | FastAPI+React, 仅参考 |
| 飞书/钉钉 | daily_stock_analysis | — | ❌ | 当前不需要远程推送 |

---

## 7. qszs-akshare-lab 建议架构（优化版）

```
qszs-akshare-lab/
├── app/
│   ├── __init__.py
│   ├── main.py              # CLI: python -m app.main probe|fetch|report <code>|audit
│   ├── config.py             # 读 watchlist.json, DB路径, 股票池过滤
│   ├── akshare_provider.py   # 封装 6 个核心接口 + retry/sleep/交易日判断
│   ├── normalizer.py         # 字段映射 + 单位统一 + 代码标准化
│   ├── storage.py            # SQLite 建表 + upsert + 查询
│   ├── data_quality.py       # 字段完整性检查 → READY/PARTIAL/NOT_READY
│   ├── indicators.py         # MA/RSI/MACD/PE分位 纯计算
│   ├── report_builder.py     # Markdown 数据摘要 → reports/daily/
│   └── ai_report.py          # (可选) LLM → reports/research/
│
├── scripts/
│   ├── probe_akshare.py      # 【任务1】探测9个接口,输出 columns+head(3)
│   ├── fetch_snapshot.py     # 【任务2】快照→SQLite
│   ├── fetch_kline.py        # 【任务3】日K线→SQLite
│   ├── fetch_financials.py   # 【第二轮】财务指标→SQLite
│   └── audit_universe.py     # 【任务4】全股票池质量审计→Markdown
│
├── data/
│   ├── watchlist.json        # 股票池 5 A股 + 3 港股
│   ├── qszs.db               # SQLite (snapshots+kline_daily+financials+data_quality+fetch_log)
│   ├── logs/                 # 运行日志
│   └── probes/               # 探测结果缓存
│
├── reports/
│   ├── daily/                # 每日 Markdown 数据摘要
│   └── research/             # AI 研究观察(第三轮)
│
├── docs/
│   ├── architecture.md
│   └── field_mapping.md      # 源字段→标准字段→单位 对照表
│
└── requirements.txt          # akshare, pandas, tenacity, (sqlite3/内置)
```

### 各模块的数据流

```
watchlist.json ──→ config.py ──→ akshare_provider.py
                                      │
                                      ↓ (调用 AKShare)
                                 akshare API
                                      │
                                      ↓ (返回 DataFrame)
                                 normalizer.py  ←── 字段映射表(docs/field_mapping.md)
                                      │
                                      ↓ (标准化后的 DataFrame)
                                 storage.py  ←──→  qszs.db (SQLite)
                                      │
                         ┌────────────┼────────────┐
                         ↓            ↓            ↓
                  data_quality.py  indicators.py  report_builder.py
                         │            │               │
                         ↓            ↓               ↓
                    qszs.db       qszs.db        reports/daily/*.md
                    (质量状态)    (衍生指标)       (Markdown 报告)
                                                     │
                                                     ↓ (可选, 第三轮)
                                               ai_report.py
                                                     │
                                                     ↓
                                             reports/research/*.md
```

---

## 8. 第一轮最小闭环（优化版）

### 任务总览

| # | 任务 | 目标 | 预估代码量 | 预计耗时 |
|---|---|---|---|---|
| 1 | `probe_akshare.py` | 验证9个AKShare接口的字段名+数据格式+单位 | ~80行 | 30min |
| 2 | `akshare_provider.py` + `storage.py` | A股/港股快照→SQLite upsert | ~250行 | 1.5h |
| 3 | `fetch_kline.py` | A股/港股120天日K线→SQLite | ~100行 | 30min |
| 4 | `normalizer.py` + `data_quality.py` | 字段标准化 + 质量READY/PARTIAL/NOT_READY | ~200行 | 1h |
| 5 | `report_builder.py` | 单股票Markdown数据摘要报告 | ~150行 | 1h |

### 任务 1：probe_akshare.py

**探测接口列表**:
```
1. ak.stock_zh_a_spot_em()         — A股快照
2. ak.stock_hk_spot_em()          — 港股快照
3. ak.stock_zh_a_hist('600519')   — A股日K线(茅台)
4. ak.stock_hk_hist('00700')      — 港股日K线(腾讯)
5. ak.stock_financial_analysis_indicator_em()  — 财务指标
6. ak.tool_trade_date_hist_sina() — 交易日历
7. ak.stock_news_em('600519')     — 个股新闻
8. ak.stock_research_report_em('600519') — 研报
9. ak.stock_hk_spot()             — 港股新浪备源
```

**输出**: `data/probes/<接口名>_<日期>.json`，每条记录包含 `{"columns": [...], "head_3": [...]}`

**成功标准**: 所有9个接口都能返回非空 DataFrame，字段名被记录下来。

### 任务 2：akshare_provider.py + storage.py

**akshare_provider.py** 核心函数:
```python
def get_a_spot() -> pd.DataFrame:
    """带 retry + sleep 的 A股快照"""
    for attempt in range(3):
        try:
            time.sleep(random.uniform(1, 3))
            df = ak.stock_zh_a_spot_em()
            return df
        except Exception as e:
            if attempt == 2: raise
            time.sleep(2 ** attempt)

def get_hk_spot() -> pd.DataFrame:
    """带 retry 的港股快照，失败时自动降级到新浪"""
    try:
        return ak.stock_hk_spot_em()
    except:
        return ak.stock_hk_spot()  # 降级
```

**storage.py** 核心函数:
```python
def init_db(db_path: str): ...
def upsert_snapshots(df: pd.DataFrame, market: str): ...
def upsert_klines(code: str, df: pd.DataFrame, market: str): ...
```

**验证命令**: `python -m scripts.fetch_snapshot`

**成功标准**: 8只股票快照入库，`SELECT COUNT(*) FROM snapshots` = 8。

### 任务 3：fetch_kline.py

拉取 `watchlist.json` 中每只股票最近120天日K线，存入 `kline_daily` 表。

**验证命令**: `python -m scripts.fetch_kline`

**成功标准**: 每只股票 K线 >= 60条(交易日约120个日历日中的60个)，OHLCV 字段无 null。

### 任务 4：normalizer.py + data_quality.py

**normalizer.py** 核心:
- A股字段映射: `{'最新价': 'price', '涨跌幅': 'change_pct', ...}` (见 2.1 节)
- 港股字段映射: 同上结构，字段名需 probe 确认
- 代码标准化: `normalize_a_code('SH600519') → '600519'`, `normalize_hk_code('1810.HK') → '00700'`
- 单位统一: 市值统一为亿元，成交额统一为万元

**data_quality.py** 核心:
```python
def check_snapshot(code, date) -> str:
    """检查快照数据完整度 → READY/PARTIAL/NOT_READY"""
    # READY: price/change_pct/volume/amount/pe_ratio/pb_ratio/total_mv 全有
    # PARTIAL: 至少有 price + change_pct
    # NOT_READY: price 都没有
```

**验证命令**: `python -m scripts.audit_universe`

**成功标准**: 每只股票有质量状态，缺失字段被标注在 `data_quality.missing_fields`。

### 任务 5：report_builder.py

**生成单股票的 Markdown 数据摘要**:

```markdown
# 贵州茅台(600519) 数据摘要
> 生成时间: 2026-07-07 15:30  数据质量: READY

## 快照行情
| 指标 | 数值 | 数据源 | 更新时间 |
|------|------|--------|----------|
| 最新价 | 1680.00 元 | 东方财富 | 2026-07-07 15:00 |
| 涨跌幅 | +1.25% | ... | ... |
| 市盈率(动态) | 28.5 | ... | ... |
| 总市值 | 2.11 万亿 | ... | ... |

## 最近5日K线
| 日期 | 开盘 | 收盘 | 最高 | 最低 | 成交量(万手) |
|------|------|------|------|------|-------------|
| ... | ... | ... | ... | ... | ... |

## 数据质量
- 快照: READY — 所有字段完整
- K线: READY — 60/60 条记录完整
- 财务: NOT_READY — 尚未采集
```

**验证命令**: `python -m app.main report 600519`

**成功标准**: `reports/daily/600519_2026-07-07.md` 存在且包含上述所有内容块。

### watchlist.json

```json
{
  "a_stocks": [
    {"code": "600519", "name": "贵州茅台"},
    {"code": "000001", "name": "平安银行"},
    {"code": "000858", "name": "五粮液"},
    {"code": "300750", "name": "宁德时代"},
    {"code": "601318", "name": "中国平安"}
  ],
  "hk_stocks": [
    {"code": "00700", "name": "腾讯控股"},
    {"code": "09988", "name": "阿里巴巴-SW"},
    {"code": "01810", "name": "小米集团-W"}
  ]
}
```

选择标准: 覆盖主板(60/00)+创业板(30) A股 + 科技/消费/金融 港股; 都是大盘蓝筹, AKShare 接口覆盖稳定。

---

## 9. 第二、三、四轮路线

### 第二轮: 财务指标 + 衍生指标 + 轻量Web

| # | 任务 | 说明 |
|---|---|---|
| 1 | `fetch_financials.py` | 调用 `stock_financial_analysis_indicator_em()` + `stock_financial_hk_analysis_indicator_em()` |
| 2 | `indicators.py` | MA(5/10/20/60), RSI(14), MACD, PE历史分位(需3年K线数据) |
| 3 | Flask 单页 | 股票列表→详情页(快照+K线图+财务表+质量标签) |
| 4 | K线图(ECharts) | 前端渲染 OHLC + 成交量柱状图 + MA均线叠加 |
| 5 | `python -m app.main fetch --all` | 一键刷新全部数据(快照+K线+财务) |

### 第三轮: AI 研究观察 + 新闻/公告

| # | 任务 | 说明 |
|---|---|---|
| 1 | `ai_report.py` | 从 FinRobot 借鉴的4维度 prompt 模板 → 调用 DeepSeek/OpenAI 兼容 API |
| 2 | 新闻采集 | `stock_news_em(symbol)` → SQLite → `report_builder.py` 增加新闻摘要 |
| 3 | 公告采集 | `stock_individual_notice_report()` → SQLite |
| 4 | 数据源标注体系 | 每条记录的 `source`/`unit`/`fetched_at`/`missing_fields` 完整 |
| 5 | 批量日报 | `report_builder.py` 支持 `--all` 参数，全池生成 |

### 第四轮: 迁移回清数智算评估

| # | 评估项 | 标准 |
|---|---|---|
| 1 | 采集稳定性 | 连续7天无接口封禁/数据缺失 |
| 2 | 字段标准化 | 对照表完整，单位统一，可直接用于主项目 |
| 3 | 数据质量 | READY/PARTIAL/NOT_READY 准确反映数据状态 |
| 4 | AI 报告质量 | 人工评估10份报告，至少7份"可用" |
| 5 | 迁移路径 | SQLite schema → PostgreSQL DDL 完成 |

---

## 10. 明确禁止清单

| 禁止项 | 原因 | 如违反的后果 |
|---|---|---|
| **全市场高频采集** | 5000+只×高频=东财封IP | AKShare 接口被封，验证仓无法继续 |
| **MongoDB** | SQLite足够轻量 | 增加运维复杂度，阻碍迁移 |
| **WebSocket实时行情** | AKShare是HTTP轮询 | 架构错误，无法实现 |
| **真实交易/下单** | 法律风险 | 绝对禁止，验证仓不涉及交易 |
| **多模型路由(litellm)** | 验证仓只需DeepSeek | 过度设计 |
| **复杂多Agent编排** | 单Agent+简单prompt足够 | 增加开发和调试成本 |
| **PDF导出** | Markdown更轻量、易版本管理 | 依赖WeasyPrint/ReportLab系统库 |
| **React/Next.js前端** | 第一轮不需要前端 | 过度设计 |
| **飞书/钉钉/Discord推送** | 本地Markdown输出即可 | 增加配置和运维成本 |
| **从daily_stock_analysis复制data_provider/** | 该模块为多源failover设计 | 代码量和复杂度远超验证仓需求 |
| **从FinRobot引入AutoGen** | 依赖pyautogen+OpenAI | 学习成本和依赖过重 |
| **从FinRobot引入FMP/Finnhub** | 付费API+美股专属 | 不适用于A股/港股验证 |

---

## 11. 最终结论

### 1. 四个项目分别最适合借鉴什么？

| 项目 | 借鉴内容 | 借鉴方式 |
|---|---|---|
| **akshare-main** | 9个具体接口的函数名、参数、源码位置 | 接口字典——开发时查阅 |
| **akshare-stock-data-fetcher-main** | 交易日判断(4行)、retry模式(pebble+retry_list)、失败记录(perfect.txt/retry.txt→fetch_log表) | 直接复用代码片段 |
| **daily_stock_analysis-main** | `normalize_stock_code()`(支持SH600519/1810.HK等)、`STANDARD_COLUMNS`、`CircuitBreaker`、`safe_float/safe_int`、Agent prompt 分离模式 | 简化后实现 |
| **FinRobot-master** | 研报4维度结构(技术/估值/基本面/风险)、Agent角色+工具链的设计模式 | 远期参考 |

### 2. 最优先看哪个项目？

**daily_stock_analysis-main** 的 `data_provider/` 目录 — 特别是:
1. `data_provider/base.py` line 70-149: `normalize_stock_code()`
2. `data_provider/base.py` line 40: `STANDARD_COLUMNS`
3. `data_provider/akshare_fetcher.py` line 952-1051: `_get_stock_realtime_quote_em()` — 快照接口字段使用示范
4. `data_provider/realtime_types.py`: `safe_float`/`safe_int`/`CircuitBreaker`

这四个代码片段可以直接指导 `akshare_provider.py` 和 `normalizer.py` 的实现。

### 3. 哪个项目代码最多但当前最不该深入？

**FinRobot-master** — 约100+ .py 文件，但依赖链: AutoGen → OpenAI API → FMP API($) → Finnhub API($) → WeasyPrint(Cairo/Pango) → ReportLab。这些依赖对于 A股/港股验证仓毫无必要。

**唯一可以现在借鉴的**: `agent_library.py` 中 Agent 角色定义的格式和研报的8章节结构。

### 4. 第一轮5项任务怎么排？

```
Week 1:
  任务1 probe_akshare.py     (0.5d)
  任务2 provider + storage    (1.0d)
  任务3 fetch_kline.py       (0.5d)
  任务4 normalizer + quality  (1.0d)
  任务5 report_builder.py    (1.0d)
```

### 5. 可迁移回清数智算的模块

| 模块 | 迁移度 | 备注 |
|---|---|---|
| `akshare_provider.py` | **高** | 接口稳定后可直接复用 |
| `normalizer.py` | **高** | 字段映射表是通用资产 |
| `data_quality.py` | **高** | 质量检查逻辑通用 |
| `indicators.py` | **高** | 纯计算，与数据源无关 |
| `storage.py` | 中 | SQLite→PostgreSQL需改写 |
| `report_builder.py` | 中 | 报告格式需适配 |
| `ai_report.py` | 中 | Prompt 需与主项目AI服务对齐 |

### 6. 最大风险和缓解

| 风险 | 等级 | 缓解 |
|---|---|---|
| **东财接口被封** | 🔴 高 | 仅8只股票小池 + sleep(1-3s) + 新浪/腾讯备源 |
| **财务字段单位未知** | 🟡 中 | probe_akshare.py 第一步就验证 |
| **港股数据不全** | 🟡 中 | 东财港股接口已包含 PE/PB/市值 |
| **AKShare版本升级** | 🟢 低 | requirements.txt 锁定版本 |

---

> **报告结束**
> 下一步: 创建 `qszs-akshare-lab/` 目录结构，进入第一轮最小闭环实现。
