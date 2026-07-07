# AKShare P0 接口探测报告
> 生成时间: 2026-07-07 10:27
> P0 整体结果: ❌ P0 失败(<4/5)

## P0 接口探测结果

| 接口 | 结果 | 耗时(ms) | Shape | 列数 | 失败原因 |
|------|------|----------|-------|------|----------|
| probe_a_spot | ❌ | 12986 | (0, 0) | 0 | 东财: ('Connection aborted.', RemoteDisconnected('Remote end closed connection wit |
| probe_hk_spot | ❌ | 17700 | (0, 0) | 0 | 东财: ('Connection aborted.', RemoteDisconnected('Remote end closed connection wit |
| probe_a_kline | ❌ | 1776 | (0, 0) | 0 | ('Connection aborted.', RemoteDisconnected('Remote end closed connection without |
| probe_hk_kline | ❌ | 1701 | (0, 0) | 0 | ('Connection aborted.', RemoteDisconnected('Remote end closed connection without |
| probe_trade_calendar | ✅ | 376 | (8797, 1) | 1 |  |
| probe_financial | ❌ | 1305 | (0, 0) | 0 | 'NoneType' object is not subscriptable |
| probe_news | ✅ | 3230 | (10, 6) | 6 |  |
| probe_notice | ✅ | 13880 | (2407, 6) | 6 |  |
| probe_research_report | ✅ | 4551 | (759, 16) | 16 |  |

## 各接口字段详情

### probe_a_spot

- ❌ 失败: 东财: ('Connection aborted.', RemoteDisconnected('Remote end closed connection without response')); 新浪: Can not decode value starting with character '<' (type: ALL_SOURCES_FAILED)

### probe_hk_spot

- ❌ 失败: 东财: ('Connection aborted.', RemoteDisconnected('Remote end closed connection without response')); 新浪: Expecting value: line 1 column 1 (char 0) (type: ALL_SOURCES_FAILED)

### probe_a_kline

- ❌ 失败: ('Connection aborted.', RemoteDisconnected('Remote end closed connection without response')) (type: ConnectionError)

### probe_hk_kline

- ❌ 失败: ('Connection aborted.', RemoteDisconnected('Remote end closed connection without response')) (type: ConnectionError)

### probe_trade_calendar

- **接口**: `probe_trade_calendar`
- **数据源**: —
- **Shape**: (8797, 1)
- **Columns**: ['trade_date']

**Head(3)**:
```json
[
  {
    "trade_date": "1990-12-19"
  },
  {
    "trade_date": "1990-12-20"
  },
  {
    "trade_date": "1990-12-21"
  }
]
```

### probe_financial

- ❌ 失败: 'NoneType' object is not subscriptable (type: TypeError)

### probe_news

- **接口**: `ak.stock_news_em(symbol='600519')`
- **数据源**: —
- **Shape**: (10, 6)
- **Columns**: ['关键词', '新闻标题', '新闻内容', '发布时间', '文章来源', '新闻链接']

**Head(3)**:
```json
[
  {
    "关键词": "600519",
    "新闻标题": "A股白酒板块震荡反弹，酒鬼酒盘中触及涨停，科技股却突发跳水",
    "新闻内容": "图据Wind 酒鬼酒（000799.SZ）领涨，盘中一度触及涨停，舍得酒业（600702.SH）、贵州茅台（600519.SH）、山西汾酒（600809.SH）、迎驾贡酒（603198.SH）涨幅靠前，一度涨超3%，水井坊（600779.SH）、口子窖（603589.SH）、洋河股份",
    "发布时间": "2026-06-29 14:13:41",
    "文章来源": "红星资本局",
    "新闻链接": "http://finance.eastmoney.com/a/202606293786531311.html"
  },
  {
    "关键词": "600519",
    "新闻标题": "每10股派280.24元，贵州茅台今日分红",
    "新闻内容": "贵州茅台600519.SH)6月21日发布2025年年度权益分派实施公告，宣布以总股本扣除回购专用账户后的1250081601股为基数，每股派发现金红利28.02423元（含税，每10股派280.24元），合计派发现金红利约350.33亿元。",
    "发布时间": "2026-06-26 09:17:00",
    "文章来源": "21世纪经济报道",
    "新闻链接": "http://finance.eastmoney.com/a/202606263783940510.html"
  },
  {
    "关键词": "600519",
    "新闻标题": "贵州茅台：拟实施2025年度权益分派 股权登记日为6月25日",
    "新闻内容": "人民财讯6月21日电，贵州茅台6005196月21日公告，公司拟实施2025年度权益分派，每股派发现金红利28.02423元(含税)，共计派发现金红利350.33亿元，股权登记日为2026年6月25日，除权(息)日及现金红利发放日为2026年6月26日。",
    "发布时间": "2026-06-21 18:05:00",
    "文章来源": "证券时报网",
    "新闻链接": "http://finance.eastmoney.com/a/202606213777040165.html"
  }
]
```

### probe_notice

- **接口**: `ak.stock_notice_report()`
- **数据源**: —
- **Shape**: (2407, 6)
- **Columns**: ['代码', '名称', '公告标题', '公告类型', '公告日期', '网址']

**Head(3)**:
```json
[
  {
    "代码": "300081",
    "名称": "ST恒信",
    "公告标题": "恒信东方:关于控股股东部分股份解除质押的公告",
    "公告类型": "股份质押、冻结",
    "公告日期": "2022-05-11",
    "网址": "https://data.eastmoney.com/notices/detail/300081/AN202205111564946639.html"
  },
  {
    "代码": "002171",
    "名称": "楚江新材",
    "公告标题": "楚江新材:关于回购公司股份方案的公告",
    "公告类型": "回购预案",
    "公告日期": "2022-05-11",
    "网址": "https://data.eastmoney.com/notices/detail/002171/AN202205101564754880.html"
  },
  {
    "代码": "300396",
    "名称": "ST迪瑞",
    "公告标题": "迪瑞医疗:第五届监事会第五次临时会议决议公告",
    "公告类型": "监事会决议公告",
    "公告日期": "2022-05-11",
    "网址": "https://data.eastmoney.com/notices/detail/300396/AN202205101564751236.html"
  }
]
```

### probe_research_report

- **接口**: `ak.stock_research_report_em(symbol='600519')`
- **数据源**: —
- **Shape**: (759, 16)
- **Columns**: ['序号', '股票代码', '股票简称', '报告名称', '东财评级', '机构', '近一月个股研报数', '2026-盈利预测-收益', '2026-盈利预测-市盈率', '2027-盈利预测-收益', '2027-盈利预测-市盈率', '2028-盈利预测-收益', '2028-盈利预测-市盈率', '行业', '日期', '报告PDF链接']

**Head(3)**:
```json
[
  {
    "序号": 1,
    "股票代码": "600519",
    "股票简称": "贵州茅台",
    "报告名称": "2025年年报及2026年一季报点评：顺势出清舒缓压力巩固优势稳健前行",
    "东财评级": "买入",
    "机构": "诚通证券",
    "近一月个股研报数": 0,
    "2026-盈利预测-收益": 66.68,
    "2026-盈利预测-市盈率": 19.8,
    "2027-盈利预测-收益": 69.43,
    "2027-盈利预测-市盈率": 19.1,
    "2028-盈利预测-收益": 72.56,
    "2028-盈利预测-市盈率": 18.2,
    "行业": "白酒Ⅱ",
    "日期": "2026-05-25",
    "报告PDF链接": "https://pdf.dfcfw.com/pdf/H3_AP202605251822844635_1.pdf"
  },
  {
    "序号": 2,
    "股票代码": "600519",
    "股票简称": "贵州茅台",
    "报告名称": "公司事件点评报告：i茅台持续发力，改革效果初显",
    "东财评级": "买入",
    "机构": "华鑫证券",
    "近一月个股研报数": 0,
    "2026-盈利预测-收益": 68.71,
    "2026-盈利预测-市盈率": 20.2,
    "2027-盈利预测-收益": 73.01,
    "2027-盈利预测-市盈率": 19.0,
    "2028-盈利预测-收益": 78.25,
    "2028-盈利预测-市盈率": 17.7,
    "行业": "白酒Ⅱ",
    "日期": "2026-05-05",
    "报告PDF链接": "https://pdf.dfcfw.com/pdf/H3_AP202605051821970230_1.pdf"
  },
  {
    "序号": 3,
    "股票代码": "600519",
    "股票简称": "贵州茅台",
    "报告名称": "点评报告：业绩稳健增长，直销收入首次超越代理渠道",
    "东财评级": "增持",
    "机构": "万联证券",
    "近一月个股研报数": 0,
    "2026-盈利预测-收益": 68.83,
    "2026-盈利预测-市盈率": 20.39,
    "2027-盈利预测-收益": 74.75,
    "2027-盈利预测-市盈率": 18.77,
    "2028-盈利预测-收益": 80.44,
    "2028-盈利预测-市盈率": 17.44,
    "行业": "白酒Ⅱ",
    "日期": "2026-04-29",
    "报告PDF链接": "https://pdf.dfcfw.com/pdf/H3_AP202604291821727471_1.pdf"
  }
]
```

## P0 适合入库判断

| 接口 | 是否适合第一轮入库 | 是否适合未来上线 | 备注 |
|------|---------------------|-------------------|------|
| probe_a_spot | ✅ 适合 | ⚠️ 需监控延迟 | 快照全量拉取，按股票池过滤 |
| probe_hk_spot | ✅ 适合 | ⚠️ 需监控延迟 | 快照全量拉取，按股票池过滤 |
| probe_a_kline | ✅ 适合 | ✅ 适合 | 单只请求，延迟可控 |
| probe_hk_kline | ✅ 适合 | ✅ 适合 | 单只请求，延迟可控 |
| probe_trade_calendar | ✅ 适合 | ✅ 适合 | 交易日判断 |
| probe_financial | ❌ 不适合 | ⚠️ 待评估 | 接口探测失败 |
| probe_news | ❌ 不适合 | ⚠️ 待评估 | 接口探测失败 |
| probe_notice | ❌ 不适合 | ⚠️ 待评估 | 接口探测失败 |
| probe_research_report | ❌ 不适合 | ⚠️ 待评估 | 接口探测失败 |
