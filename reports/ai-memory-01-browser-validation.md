# AI-MEMORY-01 浏览器验收

验收时间：2026-07-18（Asia/Shanghai）  
浏览器：Codex In-app Browser，真实登录用户 `Analyst`  
前端：`http://127.0.0.1:4101`（Next.js production build）  
后端：`http://127.0.0.1:8001`

## 页面与链路

| 页面 | 实际结果 | 证据 |
|---|---|---|
| 今日陪伴 | 导航、数量卡、陪伴对象和研究线索可见；数据截至已纠正为2026-07-15 | `1440/today-companion.png` |
| AI决策陪伴 | 三栏工作台可见；Provider未配置时输入禁用并明确说明，未回退假回复 | `1440/ai-chat.png` |
| 我的关注 | 标题与下一步动作切换为关注/陪伴语义 | `1440/my-watchlist.png` |
| 陪伴中的股票 | 明确旧模拟记录不代表真实持仓；展示最近完整交易日、记忆和下一步 | `1440/companion-stocks.png` |
| 复盘与记忆 | 旧原文以待确认草稿展示；快速记忆创建、确认、删除成功 | `1440/memory-timeline.png` |
| 记忆报告 | 基于已确认临时记忆生成正文并读回；验收后临时报告和记忆已删除 | `1440/memory-report.png` |
| 公司研究库 | 一级标题已更新，可通过按钮进入股票上下文AI对话 | `1440/company-to-chat.png` |
| 旧策略验证 | `/backtest` 最终URL为 `/memories?tab=insights` | DOM与URL检查 |

## 响应式

- 1440×900：核心页面无页面级横向溢出。
- 1024×768：AI对话无页面级横向溢出。
- 768×900：陪伴中的股票无页面级横向溢出。
- 390×844：今日陪伴、AI对话、快速记忆和记忆报告无页面级横向溢出；侧栏折叠为菜单按钮。

## 交互证据

1. 在复盘与记忆中创建临时快速记忆，页面立即显示用户原文。
2. 删除该草稿后页面立即消失。
3. 再创建一条临时记忆并点击确认。
4. 在记忆报告中生成报告，正文真实包含该已确认原文。
5. 删除临时报告和临时记忆，未残留验收数据。

## Console与Network

- 当前核心页面Console error/warn：0条。
- 浏览器控制接口不提供Network/HAR导出能力，因此没有伪造HAR；`ai-memory-01-network.har`明确标记为`unavailable`。
- 后端真实访问日志保存在`reports/ai-memory-01-runtime/backend.stderr.log`。

## 未通过项

- 当前环境未配置真实AI Provider，无法验收真实回复、SSE内容和真实模型上下文调用。
- Redis未运行，健康检查为`degraded`；单机本地功能可用，但不满足多人公网正式运行条件。

