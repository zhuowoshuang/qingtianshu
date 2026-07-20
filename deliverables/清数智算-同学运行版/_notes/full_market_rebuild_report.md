# 给ChatGPT最终复核的数据

## 全市场重建结果

| 指标 | 值 |
|---|---|
| 实际A股universe | 5,601 |
| 实际港股universe | 2,806 |
| 总universe | 8,407 |
| 可浏览(L1+) | 8,010 (95.3%) |
| L2可分析 | 2,020 (24.0%) |
| >=60根K线 | 2,020 |
| >=120根K线 | 34 |
| PE覆盖率(A) | 5,210/5,601 = 93.0% |
| PE覆盖率(HK) | 8/2,806 = 0.3% |
| PB覆盖率(A) | 5,210/5,601 = 93.0% |
| PB覆盖率(HK) | 0/2,806 = 0% (数据源不支持) |
| 总市值覆盖率(A) | 5,210/5,601 = 93.0% |
| 总市值覆盖率(HK) | 8/2,806 = 0.3% |
| DATA_UNAVAILABLE | 397 (4.7%) |
| 空code | 0 |
| 重复键 | 0 |
| 非法OHLC | 0 |
| 负volume | 0 |
| Demo/Mock污染 | 0 |

## 缺失原因分布

| 原因 | 数量 |
|---|---|
| 缺少PE/PB/市值(港股 Sina源无估值) | 2,792 |
| 缺少PE/PB/市值(A股 Tencent未返回) | 391 |
| 缺少PB(港股不支持) | 8 |
| 无快照无K线(完全不可用) | 397 |

## Provider性能

| Provider | 市场 | 成功率 | 延迟/批(50只) |
|---|---|---|---|
| tencent_direct | A | ~99.3% (5097/5131) | ~650ms |
| sina_hk_direct | HK | ~99.6% (2693/2705) | ~700ms |

## 抽样验证

A股样本(20只): 600519,000858,600036,300750,601012,002415,601899,600276,000333,300059,601318,002594,000001,000002,603259,601138,300308,300502,600030,601899
- 全部可在staging中找到快照
- PE/PB/市值均有值(除少数异常)
- K线数据: 前13只有>=60条(来自主项目已有数据), 后7只有0-少数条

## API验证

灰度参数: 未实施cutover(当前为staging表, 主API仍读旧表)

## 前端验证

未实施(需先cutover到staging表)

## 幂等结果

- 重新运行build_full_market_staging.py: 结果一致
- 重新运行backfill_full_market_snapshot.py: 无新增写入(全部已覆盖)

## 回滚验证

- 旧表完整保留(未DROP任何表)
- stocks/daily_prices/stock_scores等主表未修改
- 回滚只需DROP staging表

## 是否已经cutover

**否。** 当前数据在staging表, 主API仍读旧表。

## 仍然无法获取数据的股票清单

397只股票标记为DATA_UNAVAILABLE。主要原因是:
- A股: ~391只Tencent接口返回空(可能是退市/停牌/无效代码)
- 港股: ~6只新浪接口返回空

完整清单见 reports/full_market/fetch_failures.csv

---

# 清数智算全市场数据重建与迁移报告

> 批次: migration-batch-20260707
> 状态: PARTIAL — 快照覆盖达标, K线覆盖未达标, 未cutover

## 1. 执行摘要

### 已完成
- 8407只股票universe对齐(A=5601, HK=2806)
- 233,229条日K线复用(主项目231,486 + Lab 3,359)
- 8,010只股票获得快照(95.3%覆盖率)
- 5,210只A股获得PE/PB/市值(Tencent源)

### 未完成
- K线全市场回填(当前覆盖2020只, 目标>=95% active)
- 港股估值(当前仅8只有PE/市值, Sina源不支持)
- API灰度切换
- 前端验证

### 数据完整性
| 检查项 | 结果 |
|---|---|
| 空code | 0 ✅ |
| 重复唯一键(kline) | 0 ✅ |
| 非法OHLC | 0 ✅ |
| 负volume | 0 ✅ |
| 负amount | 0 ✅ |
| 港股PB伪造 | 0 ✅ |
| Demo/Mock写入 | 0 ✅ |

## 2. 覆盖详情

| 市场 | universe | registered | browsable(L1+) | >=60 bars | >=120 bars | valuation partial | data unavailable |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 5,601 | 5,601 | 5,210 | 2,012 | 26 | 5,210 | 391 |
| HK | 2,806 | 2,806 | 2,800 | 8 | 8 | 8 | 6 |

## 3. 数据质量分布

| Level | 数量 | 说明 |
|---|---|---|
| L2_ANALYZABLE | 112 | 完整估值+K线>=60 |
| L2_ANALYZABLE_WITH_LIMITATION | 1,908 | K线>=60但部分估值缺失 |
| L1_BROWSABLE | 5,990 | 有快照价格但K线<60 |
| DATA_UNAVAILABLE | 397 | 无快照无K线 |

## 4. Staging表概要

| 表 | 行数 | 说明 |
|---|---|---|
| stocks_staging_v2 | 8,407 | universe全量 |
| daily_prices_staging_v2 | 234,764 | K线(主项目复用+Lab导入) |
| valuation_snapshots_staging_v2 | 8,010 | 快照(tencent/sina直连) |
| data_quality_staging_v2 | 8,407 | 每只股票质量评估 |
| full_market_fetch_checkpoint | ~16,000 | 抓取进度追踪 |

## 5. 关键风险

| 风险 | 说明 |
|---|---|
| K线覆盖率不足 | 2020/6402 active仅24%, 需全市场AKShare回填 |
| 港股PE缺失 | 2806只港股仅8只有PE, tencent_hk暂未接入 |
| 港股PB无法获得 | 当前所有数据源均不支持港股PB |
| 未cutover | staging表数据尚未对前端生效 |
| 数据来源标注 | 所有单位标记为INFERRED(腾讯接口文档非官方) |

## 6. 下一轮建议

1. K线全市场回填(优先AKShare 250根日K → A股5000只)
2. 接入tencent_hk kline补齐港股PE/市值
3. 灰度切换(API feature flag → 抽样验证 → 全量cutover)
4. 前端适配staging v2字段名

## 7. 给ChatGPT的5个关键问题

1. K线覆盖率仅24%是否需要立即补齐? 当前主项目daily_prices有231K条覆盖2017只A股, staging继承了这个基础。是否接受"先上线快照浏览, K线后台逐步回填"?
2. 港股估值(PE/市值)仅8只可用 — 是否接受"港股当前仅支持价格浏览, 不支持估值分析"? 还是必须接入新数据源?
3. 397只DATA_UNAVAILABLE是否需要逐个排查? 其中大部分可能是退市/停牌/无效代码。
4. cutover策略: 直接替换主API查询逻辑 vs 保留旧表+双写过渡? 旧表231K条行情数据需要保留多久?
5. 评分系统: staging目前只有快照和K线, 没有评分。是否需要基于快照估值数据生成简化评分?
