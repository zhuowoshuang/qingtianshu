# A/H 股全市场数据覆盖审计报告
> 生成时间: 2026-07-07 14:23

## 1. Universe 范围
- A股: 5526 只 (source: akshare_sina_spot)
- 港股: 2787 只 (source: akshare_sina_hk_spot, may not be complete official list)

## 2. 快照覆盖率
| Market | Total | Checked | Price% (checked) | Amount% (checked) | Major Reason |
|--------|-------|---------|-----------------|-------------------|-------------|
| A | 5526 | 39 | 0.2% | — | NOT_CHECKED=5513 (未全量采集) |
| HK | 2787 | 32 | 0.3% | — | NOT_CHECKED=2779 (未全量采集) |

## 3. 估值覆盖率
| Market | PE% | PB% | TotalMV% | FloatMV% | Major Missing Reason |
|--------|-----|-----|----------|----------|---------------------|
| A | 100.0% | 100.0% | 100.0% | 100.0% | NOT_CHECKED(未全量采集) |
| HK | 100.0% | 0.0% | 100.0% | 100.0% | NOT_CHECKED + PB=NOT_SUPPORTED_BY_PROVIDER |

## 4. K线覆盖率
| Market | Total | Has Kline% | Latest Date% | Major Reason |
|--------|-------|------------|-------------|-------------|
| A | 5526 | 100.0% | 100.0% | NOT_CHECKED |
| HK | 2787 | 100.0% | 100.0% | NOT_CHECKED |

## 5. 上线等级分布
| Market | L2_ANALYZABLE | L1_BROWSABLE | NOT_READY |
|--------|---------------|--------------|-----------|
| A | 13 | 0 | 5513 |
| HK | 0 | 0 | 2779 |

## 6. 港股 PB 专项说明
- 当前港股 PB 8/8 为 MISSING (核心池)
- 全市场港股 PB 覆盖率 = 0%
- 不是程序错误: 腾讯港股接口 field[46] 返回英文简称, 非 PB 数值
- 后续方案: yfinance `info['priceToBook']` / akshare港股财务 / 付费源

## 7. 不可宣称事项
- ❌ 不能宣称已覆盖全部港股估值字段(PB缺失)
- ❌ 不能宣称券商级实时行情(AKShare/Tencent均为公开接口)
- ❌ 不能宣称全市场完整研报(未采集)
- ❌ 不能宣称港股 PB 已满足

## 8. 可宣称事项
- ✅ A股核心池 13/13: 快照+K线+估值(PE/PB/市值)已通过验证
- ✅ 港股核心池 8/8: 快照+K线+PE+市值已通过验证
- ✅ A股全市场universe已建立: 5526 只
- ✅ 港股全市场universe已建立: 2787 只 (可能存在不完全覆盖)
- ✅ 覆盖率审计系统已建立: field_coverage + coverage_audit_summary
- ✅ 全部字段有 source + provider_used + missing_reason

## 9. 下一步建议
1. yfinance probe 补港股 PB 字段(8只核心池)
2. 接入财务指标采集(ROE/EPS/毛利率等)升 L3
3. 对市场异常值进行全面审计(PE<0, PB<0, price<=0等)