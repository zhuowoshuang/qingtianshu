# 迁移验收清单

> 逐项勾选, 全部通过后方可进入下一阶段

## 前置检查

- [ ] 主项目 git status 干净 (无未提交变更)
- [ ] qszs-akshare-lab `python -m scripts.regression_core_data_integrity` 全部通过 (exit 0)
- [ ] 主项目 `npm run build` / `python main.py` 正常启动

## 阶段 1 验收

- [ ] `GET /api/core-pool/readiness` 返回 200
- [ ] `distribution.L2_ANALYZABLE` = 13
- [ ] `distribution.L2_ANALYZABLE_WITH_PB_MISSING` = 8
- [ ] `distribution.NOT_READY` = 0
- [ ] 非核心股票在列表页灰色不可点击
- [ ] `SELECT COUNT(*) FROM kline_daily WHERE code IS NULL OR code=''` = 0
- [ ] `SELECT COUNT(*) FROM data_quality WHERE readiness_level='L3_REPORTABLE'` = 0

## 阶段 2 验收

- [ ] `GET /api/stocks/A/600519/snapshot` 返回 price + PE + PB + 市值
- [ ] `GET /api/stocks/HK/00700/snapshot` 返回 pb_ratio=null + pb_reason
- [ ] `GET /api/stocks/A/600519/kline` 返回 bars >= 60
- [ ] `GET /api/stocks/A/600519/valuation` 返回 PE + PB + 市值非null
- [ ] `GET /api/provider-stats` 返回 >= 4 条 provider 记录
- [ ] 港股详情页 PB 栏显示 "暂无，当前数据源不支持"
- [ ] 个股详情页无 AI/信号/回测入口
- [ ] `SELECT COUNT(DISTINCT code) FROM kline_daily` = 21
- [ ] `SELECT COUNT(*) FROM snapshots WHERE market='HK' AND pb_ratio IS NOT NULL` = 0

## 阶段 3 验收

- [ ] `GET /api/reports/A/600519/data-summary` 返回 Markdown
- [ ] 报告含 "数据来源" 章节
- [ ] 报告含 "缺失字段" 或 "不可生成的结论"
- [ ] 报告不含 "买入/卖出/目标价/AI观点/财务分析"
- [ ] 港股报告 PB 部分自动跳过或标注缺失

## 全局验收

- [ ] 所有页面 footer 含 "数据仅供研究参考，不构成投资建议"
- [ ] 没有页面显示 "实时行情" (只能是 "快照行情")
- [ ] 没有页面显示 "全市场已覆盖"
- [ ] 没有页面显示 L3_REPORTABLE badge
- [ ] 没有页面显示 AI 分析/投资建议
- [ ] signals 页面不存在或显示 "建设中"
- [ ] backtest 页面不存在或显示 "建设中"
