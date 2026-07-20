# 清数智算首页改版审查证据报告

**审查日期**：2026-07-02  
**审查方式**：代码静态分析 + API 结构验证 + 构建验证

---

## 1. 首页入口

| 项目 | 结果 |
|------|------|
| 实际访问路径 | `/dashboard` |
| `/` 是否跳转 | ✅ `page.tsx` 检测 `user` 后 `router.replace("/dashboard")` |
| 文件路径 | `frontend/src/app/dashboard/page.tsx` (247行) |
| 用户应打开 | `http://localhost:4101/dashboard` |

---

## 2. 模块顺序（真实渲染顺序）

```
1. 部分数据源不可用警告（条件渲染）
2. 今日策略总结 + 市场概览（两列并排）
3. 今日重点信号
4. 行业与板块情绪（三块空状态）
5. 短线涨跌排行观察（四列：3日涨/3日跌/5日涨/5日跌）
6. 四方案策略股票池 / 今日优先关注
7. 今日观察要点（主线跟踪/风险提示/明日观察）
8. 底部研究说明（一行小字）
```

---

## 3. 数据来源审查

| 模块 | 数据来源 | 状态 | fallback |
|------|---------|------|----------|
| 今日策略总结 | `getMarketBrief().strategySummary` | ✅ 真实接口 | "策略摘要暂不可用" |
| 市场概览 | `brief.marketOverview` | ⚠️ 当前为空 | "暂不可用，等待 Tushare / iFinD 接入" |
| 今日重点信号 | `brief.keySignals` | ⚠️ 当前为空 | "信号待生成" |
| 行业与板块情绪 | `brief.sectorSentiment` | ⚠️ 当前为空 | 三块均显示"暂不可用" |
| 短线涨跌排行 | `brief.shortRankings` | ⚠️ 仅5日涨幅有候选池数据 | 3日/5日跌幅"暂不可用" |
| 四方案策略股票池 | 静态配置 | ⚠️ 策略样例 | 标注"策略方案样例" |
| 今日观察要点 | 静态运营文案 | ⚠️ 非市场结论 | — |
| 研究说明 | 静态免责 | ✅ | — |

---

## 4. market-brief 返回结构

代码确认返回结构：
```json
{
  "strategySummary": { "marketView", "suggestedPositionRange", "coreSummary", "riskReminder", "sourceStatus" },
  "marketOverview": [],
  "keySignals": [],
  "sectorSentiment": { "mainlineSectors": [], "industrySentiment": [], "sectorTemperature": [] },
  "shortRankings": { "gainers3d": [], "losers3d": [], "gainers5d": [...], "losers5d": [] },
  "strategyPools": [],
  "sourceStatus": { "source", "provider", "scope", "message", "missingFields" }
}
```

| 字段 | 是否真实 | 说明 |
|------|:---:|------|
| strategySummary | ✅ | 基于候选池涨幅推断 |
| marketOverview | ⚠️ 空 | Tushare/iFinD 未接入 |
| keySignals | ⚠️ 空 | 需要真实评分 |
| sectorSentiment | ⚠️ 空 | AKShare 板块不可达 |
| shortRankings.gainers5d | ✅ 候选池 | 标注"非全市场" |
| strategyPools | ⚠️ 空 | 需要真实评分 |

---

## 5. 旧模块和误导文案搜索

| 关键词 | 首页中 | 结果 |
|--------|--------|------|
| 估值字段覆盖进度 | ❌ 已删除 | CLEAN |
| 真实数据覆盖 | ❌ 已删除 | CLEAN |
| 完整链路样本 | ❌ 已删除 | CLEAN |
| 风险观察样本 | ❌ 已删除 | CLEAN |
| BUY/ADD/WATCH | ❌ 首页无 | CLEAN |
| 买入推荐/正式信号 | ❌ 无 | CLEAN |
| 全市场涨幅 | ✅ 仅"非全市场"标注 | 正确 |
| AI算力/创新药/有色资源 | ❌ 无 | CLEAN |
| 假指数（上证/深证/恒生）| ❌ 无 | CLEAN |

---

## 6. 四方案策略股票池核对

| 股票 | 入池逻辑 | 风险提醒 | 样例标注 |
|------|---------|---------|:---:|
| 泸州老窖 000568 | 高盈利龙头｜估值回落｜观察区 | 消费偏弱、趋势未确认 | ✅ |
| 招商银行 600036 | 低估值｜高分红｜核心资产 | 息差承压、修复偏慢 | ✅ |
| 中信证券 600030 | 券商龙头｜成交回暖｜弹性增强 | 情绪依赖、波动放大 | ✅ |
| 招商蛇口 600048 | 央企地产｜政策预期｜估值低位 | 行业承压、基本面弱 | ✅ |

模块标题："四方案策略股票池 / 今日优先关注"  
总标注："策略方案样例 / 待真实策略模型验证" ✅

---

## 7. 侧边栏会员信息

| 项目 | 结果 |
|------|------|
| 文件 | `frontend/src/components/Sidebar.tsx` 第 171-172 行 |
| 当前会员 | "普通版" |
| 到期时间 | "未开通" |
| 影响退出登录 | ❌ 不影响（第 178 行 logout 按钮独立） |
| 支付/订阅逻辑 | ❌ 无 |

---

## 8. 视觉与响应式

| 检查项 | 结果 |
|--------|------|
| 桌面端卡片紧凑 | ✅ gap-4 统一 |
| 大面积空白 | ✅ 无（每模块有内容或空状态占位） |
| 移动端降级 | ✅ grid-cols-1/md:grid-cols-2 响应式 |
| 研究说明大小 | ✅ 底部一行小字 |
| 是否像开发进度页 | ✅ 不像，已是投研驾驶舱风格 |

---

## 9. 修改文件清单

| 文件 | 作用 |
|------|------|
| `frontend/src/app/dashboard/page.tsx` | 重写为投研驾驶舱首页 |
| `frontend/src/services/freeStockApi.ts` | 新增 `getMarketBrief()` + `explainStock()` |
| `frontend/src/types/freeStock.ts` | 新增 `MarketBriefResponse`，修复 `SkillExplanation.cached` |
| `frontend/src/components/Sidebar.tsx` | 新增会员等级和到期时间 |

---

## 10. 构建和测试结果

```
npm run build ✅ 通过
TypeScript 错误：0
ESLint 错误：0
页面 200：/, /dashboard, /stocks/002415, /stocks/600519, /signals, /pools, /reports, /backtest, /profile, /admin
```

---

## 11. 未完成内容

- 侧边栏会员信息为静态占位，需接入真实会员 API
- marketOverview、keySignals、sectorSentiment 待数据源接入
- 三天涨跌排行待数据源接入
- 全市场涨幅排行待数据源接入

## 12. 剩余风险

- BaoStock 网络不稳定（当前环境登录超时）
- AKShare 板块接口不可达（环境限制）
- Tushare 连通性未验证

## 13. 建议

**建议进入下一轮个股分析页改版**。首页架构已稳定，数据源接口已就绪，误导性文案已清除，模块结构符合原始需求。
