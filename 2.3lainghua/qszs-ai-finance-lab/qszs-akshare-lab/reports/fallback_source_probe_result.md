# 多源快照 Fallback 探测报告
> 生成时间: 2026-07-07 10:41

## 探测汇总

| Provider | Market | Success | Elapsed(s) | Usable Fields | P0 Ready | 上线候选 |
|----------|--------|---------|------------|---------------|----------|----------|
| akshare_a_spot_em | A | ✅ | 24.46 | 代码, 名称, 最新价, 涨跌额, 涨跌幅 | ❌ | ❌ |
| akshare_hk_spot_em | HK | ❌ | 21.26 |  | ❌ | ❌ |
| tencent_direct_a | A | ✅ | 0.21 | price, change_pct, pe_ratio, pb_ratio, total_market_cap | ✅ | ✅ |
| sina_direct_a | A | ✅ | 0.19 | price, change_pct, volume, amount, high | ❌ | ❌ |
| sina_direct_hk | HK | ✅ | 0.13 | price, change_pct, volume, amount, high | ✅ | ❌ |
| efinance_a | A | ❌ | — |  | ❌ | ❌ |
| pytdx | — | ⬜ | — |  | ❌ | ❌ |
| yfinance_hk | HK | ❌ | — |  | ❌ | ❌ |

### akshare_a_spot_em
- **success**: True
- **market**: A
- **shape**: (5526, 14)
- **columns**: ['代码', '名称', '最新价', '涨跌额', '涨跌幅', '买入', '卖出', '昨收', '今开', '最高', '最低', '成交量', '成交额', '时间戳']
- **elapsed_s**: 24.46
- **usable_fields**: ['代码', '名称', '最新价', '涨跌额', '涨跌幅', '买入', '卖出', '昨收', '今开', '最高', '最低', '成交量', '成交额', '时间戳']
- **missing_fields**: []
- **p0_ready**: False
- **production_ready**: False
- **risk**: 间歇可用

### akshare_hk_spot_em
- **success**: False
- **market**: HK
- **shape**: None
- **columns**: []
- **elapsed_s**: 21.26
- **usable_fields**: []
- **missing_fields**: ['PE/PB/Cap']
- **p0_ready**: False
- **production_ready**: False
- **risk**: 东财 push2 反爬, 100% 失败于当前网络

### tencent_direct_a
- **success**: True
- **market**: A
- **shape**: (2, 18)
- **columns**: ['code', 'name', 'price', 'open_price', 'pre_close', 'high', 'low', 'volume', 'amount', 'change_pct', 'turnover_rate', 'pe_ratio', 'pb_ratio', 'total_market_cap', 'float_market_cap', 'amplitude', 'volume_ratio', 'provider_timestamp']
- **elapsed_s**: 0.21
- **usable_fields**: ['price', 'change_pct', 'pe_ratio', 'pb_ratio', 'total_market_cap', 'float_market_cap', 'volume', 'turnover_rate', 'volume_ratio']
- **missing_fields**: []
- **p0_ready**: True
- **production_ready**: True
- **risk**: 单股票查询, 13只需13次HTTP, 每次~0.1s

### sina_direct_a
- **success**: True
- **market**: A
- **shape**: (2, 11)
- **columns**: ['code', 'name', 'price', 'open_price', 'pre_close', 'high', 'low', 'volume', 'amount', 'change_pct', 'provider_timestamp']
- **elapsed_s**: 0.19
- **usable_fields**: ['price', 'change_pct', 'volume', 'amount', 'high', 'low', 'open']
- **missing_fields**: ['pe_ratio', 'pb_ratio', 'total_market_cap', 'float_market_cap', 'turnover_rate']
- **p0_ready**: False
- **production_ready**: False
- **risk**: 无PE/PB/市值, 仅基本行情

### sina_direct_hk
- **success**: True
- **market**: HK
- **shape**: (2, 11)
- **columns**: ['code', 'name', 'price', 'open_price', 'pre_close', 'high', 'low', 'volume', 'amount', 'change_pct', 'provider_timestamp']
- **elapsed_s**: 0.13
- **usable_fields**: ['price', 'change_pct', 'volume', 'amount', 'high', 'low', 'open']
- **missing_fields**: ['pe_ratio', 'pb_ratio', 'total_market_cap', 'float_market_cap']
- **p0_ready**: True
- **production_ready**: False
- **risk**: 港股无PE/PB/市值, 仅基本行情

### efinance_a
- **success**: False
- **market**: A
- **shape**: None
- **columns**: []
- **elapsed_s**: —
- **usable_fields**: []
- **missing_fields**: []
- **p0_ready**: None
- **production_ready**: None
- **risk**: —

### pytdx
- **success**: False
- **market**: —
- **shape**: None
- **columns**: []
- **elapsed_s**: —
- **usable_fields**: []
- **missing_fields**: []
- **p0_ready**: None
- **production_ready**: None
- **risk**: —

### yfinance_hk
- **success**: False
- **market**: HK
- **shape**: None
- **columns**: []
- **elapsed_s**: —
- **usable_fields**: []
- **missing_fields**: []
- **p0_ready**: None
- **production_ready**: None
- **risk**: —
