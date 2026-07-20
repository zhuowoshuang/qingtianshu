# Round 3A E2E evidence

本目录暂未放置截图或 HAR。当前环境无法启动含 SQLAlchemy 依赖的后端，因此没有通过真实登录态访问 `/candidates`、候选详情、`/backtest`、历史回放或 `/reports`，不伪造浏览器记录。

补验顺序：登录后访问 `/candidates`，切换主线集中/组合分散，输入历史日期回放；打开候选详情并生成每日候选报告；访问 `/backtest` 检查 T+1 开盘和 VWAP 文案；访问 `/reports` 打开三类报告；分别在 1440px、1024px、390px 检查无横向溢出和 Console/Network。
