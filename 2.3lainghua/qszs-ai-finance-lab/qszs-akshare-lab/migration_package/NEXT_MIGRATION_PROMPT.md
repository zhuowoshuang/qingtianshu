# 清数智算核心池迁移执行提示词

> 使用方式: 把清数智算主项目目录放入当前大文件夹后, 将以下提示词复制发送给 Claude Code。

---

请执行清数智算主项目核心池 readiness badge 迁移。

## 第一阶段: 只读定位主项目

请先输出 "正在定位清数智算主项目目录"。

要求:
1. 在当前大文件夹中搜索清数智算主项目目录 (可能是 `qszs-main/`, `qszs-platform/`, 或其他名称)。
2. 找到后列出主项目的前端/后端/数据库/路由结构。
3. 识别以下页面的源码位置:
   - 股票列表页
   - 个股详情页
   - 报告页
   - dashboard/驾驶舱
   - signals/信号中心
   - backtest/回测
   - 数据中心/管理后台
4. 识别主项目 API 路由文件。
5. 识别主项目数据库 schema (表结构)。
6. 输出 "主项目差异审计报告", 包括:
   - 当前已有但验证仓不支持的功能
   - 验证仓已有但主项目缺少的字段
   - code/market 格式差异

**禁止**: 修改主项目代码、新增功能、迁移文件、修改数据库。

---

## 第二阶段: 对照 migration_package

请读取 `qszs-akshare-lab/migration_package/` 下的以下文件:

- README.md
- MIGRATION_SCOPE.md
- DATA_CONTRACT.md
- API_CONTRACT.md
- DB_SCHEMA_CONTRACT.md
- FRONTEND_CONTENT_RULES.md
- ACCEPTANCE_SQL.md
- files_manifest.json
- RISKS_AND_LIMITATIONS.md

对照主项目现有结构, 输出 "迁移匹配报告":

| 验证仓模块 | 主项目已有? | 可迁? | 需适配? | 风险 |

**禁止**: 修改代码、新增功能、做 AI、补数据源。

---

## 第三阶段: 第一轮 — 只迁 readiness badge

**这是唯一允许迁移的内容。**

只迁以下字段到主项目:
- `code`, `market`, `name`
- `readiness_level` (L2_ANALYZABLE / L2_ANALYZABLE_WITH_PB_MISSING / NOT_CHECKED)
- `snapshot_status`, `kline_status`
- `missing_fields`
- `provider_used`
- `latest_trade_date`
- `fetched_at`
- `confidence_level`

**具体操作**:
1. 在主项目数据库新建 `data_quality` 表 (参考 `DB_SCHEMA_CONTRACT.md`)
2. 在主项目 API 层新增 `GET /api/core-pool/readiness` endpoint (参考 `API_CONTRACT.md`)
3. 在主项目前端股票列表页增加 readiness badge:
   - 核心池 21 只显示真实 readiness
   - 非核心池显示 "未检查" 灰色不可点击
4. 在主项目前端个股详情页增加数据状态横幅:
   - 港股 PB 缺失必须显示 "PB 暂无，当前数据源不支持"
   - 不能显示 PB 数值或 PB 分析

**绝对禁止迁移**:
- AI 报告 / AI 研究观察
- 财务分析 (ROE/EPS/毛利率/现金流)
- 新闻/公告/研报
- 交易信号
- 回测
- 全市场覆盖声明
- K线图组件 (本轮不迁)
- 估值卡片 (本轮不迁, 仅 readiness badge)
- 数据摘要报告 (本轮不迁)

**绝对禁止的文案**:
- "全市场已覆盖"
- "实时行情" — 只能说 "快照行情" 或 "准实时行情"
- "券商级数据"
- "AI 投研报告已完成"
- "买入/卖出/目标价/仓位建议"
- "港股估值完整"

---

## 第四阶段: 验收与回滚

验收清单:
- [ ] `GET /api/core-pool/readiness` 返回 200
- [ ] `L2_ANALYZABLE = 13`
- [ ] `L2_ANALYZABLE_WITH_PB_MISSING = 8`
- [ ] `L3_REPORTABLE = 0`
- [ ] 核心池 21 只在列表中可点击, 其余灰色不可点击
- [ ] 个股详情页无 AI/财务/信号/回测入口
- [ ] 所有页面有 "数据仅供研究参考，不构成投资建议"
- [ ] 主项目 build/test 通过

运行 `qszs-akshare-lab/migration_package/ACCEPTANCE_SQL.md` 中的全部 10 条 SQL。

如果任何一条失败: **停止迁移, 执行回滚, 不进入第二阶段**。

回滚: 删除 `data_quality` 表, 删除 `/api/core-pool/readiness` endpoint, git revert。

---

## 严格禁止 (违反则迁移失败)

- 宣称 "已覆盖全市场"
- 显示 L3_REPORTABLE
- 隐藏港股 PB 缺失
- 让非核心池股票可点击到数据页
- 生成 AI 报告/投资建议
- 把 NOT_CHECKED 显示为可分析
- 一上来就迁 K线、报告 (本轮只迁 readiness badge!)
