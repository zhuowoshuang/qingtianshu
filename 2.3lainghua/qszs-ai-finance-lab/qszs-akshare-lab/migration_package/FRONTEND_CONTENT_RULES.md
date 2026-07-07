# 前端内容规则

> 规定未来清数智算主项目各页面允许/禁止展示的内容。

---

## 股票列表页

### 允许展示
- readiness badge (L2_ANALYZABLE / L2_ANALYZABLE_WITH_PB_MISSING / NOT_CHECKED)
- 核心池 21 只: 可点击进入详情
- 非核心池: 灰色行, 不可点击, 显示 "未检查"
- 列表顶部统计: "核心池已验证: 21/21 | 全市场登记: 8313"
- ready状态的price/PE/市值缩略值
- latest_trade_date

### 禁止展示
- 评分/星级/信号图标
- AI 观点/情绪标签
- 全市场 5000+ 全部可点击筛选
- "覆盖全部 A股/港股数据"
- 未验证选股推荐

---

## 个股详情页

### 允许展示
- **数据状态横幅**: readiness badge + "最后更新: YYYY-MM-DD HH:MM via {provider}"
- **快照卡片**: price, change_pct, PE, PB(或PB缺失提示), 总市值, 换手率, 量比
- **K线区域**: 日K线OHLC图, 标注 "前复权(qfq) / {provider}"
- **估值卡片**: PE, PB, 总市值, 流通市值
- **缺失字段面板**: 港股 PB → "PB 暂无，当前数据源不支持"
- **Provider 信息**: "快照: tencent_direct | K线: tencent_a_kline | 置信度: HIGH"
- **数据质量面板**: readiness + missing_fields 清单

### 禁止展示
- 财务分析 (ROE/EPS/毛利率/净利率/营收/现金流)
- 新闻/公告/研报列表
- AI 研究观察 / 投资观点
- 买入/卖出/目标价/仓位建议
- 港股 PB 数值或 PB 对比分析
- 技术指标信号 (MACD金叉/死叉等)

---

## 报告页

### 允许展示
- 数据摘要标题: "{name}({code}) 数据摘要 — 非投资建议"
- 快照行情表 (price, PE, PB, 市值, 涨跌幅)
- 最近5日K线表
- 估值字段表
- 数据质量状态: readiness badge + missing_fields
- 数据来源: provider_used + source_function + fetched_at
- 不可生成的结论: "财务数据未验证，本报告不生成财务分析"
- 港股: "PB数据不可用，估值分析不含PB维度"
- Footer: "此报告仅为数据摘要，不构成投资建议"

### 禁止展示
- "AI 深度研报"
- "投资建议" 或 "评级"
- "目标价预测"
- "财务表现分析"
- "新闻事件驱动分析"
- "机构研报汇总"
- 买入/卖出/持仓建议

---

## Dashboard/驾驶舱

### 允许展示
- 核心池验证状态: "21/21 L2 Ready"
- Provider 健康面板: 成功率, 平均延迟
- 已检查 vs 未检查: "checked=21, not_checked=8292"
- 核心池 readiness 饼图 (L2=13, L2_PB=8)

### 禁止展示
- "全市场已覆盖 XX%"
- 覆盖热力图 / 覆盖地图
- "券商级行情"
- 全市场 AI 结论
- 实时行情 ticker

---

## 数据中心页

### 允许展示
- Universe 登记数: A=5526, HK=2787
- 已检查: 21
- Provider 成功率表
- checked_coverage_pct (已检查口径)
- universe_coverage_pct (全市场口径, 标注 "仅 0.25% 已检查")

### 禁止展示
- "全市场已覆盖"
- 单一 "覆盖率" 数字 (必须是双口径)
- 未区分 checked/universe 的百分比
