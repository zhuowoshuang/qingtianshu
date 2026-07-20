# PAGE-04C 验收结论

状态：partially_completed

## 已完成并验证

- `/reports?preview=1` 在 isolated_acceptance 环境以受控数据展示 6 份报告，覆盖每日候选、单股研究摘要、策略验证三类；预览数据不通过正式列表接口返回。
- `/reports` 正式路径继续请求 `GET /api/reports?...&archived=false`，未以预览样本补齐空数据。
- 1440px 与 1024px 已使用 `minmax(300px,360px) minmax(0,1fr)` 左侧列表与右侧阅读器工作区；768px、390px 退化为单列。
- 报告页顶栏搜索已在 A 股受限模式显示“搜索股票、板块、代码（A股）”。
- 阅读器归档按钮调用 `archiveReport(id)`；“查看已归档报告”通过 `/reports?archived=1` 请求服务端 `archived=true`。
- `insufficient` 与 `price_driven` 评分在正式信号阈值前被拦截为 `DATA_INSUFFICIENT`，不再生成 BUY/ADD。

## 实际命令与结果

| 命令 | 结果 |
| --- | --- |
| `npm run typecheck` | 通过 |
| `npm test -- --run` | 通过；4 files / 11 tests（含 PAGE-04 预览专项 2 项） |
| `npm run lint` | 通过，5 条既有 warning |
| `npm run build` | 通过，5 条既有 warning；首次因页面额外导出失败，收回导出后通过 |
| `python -m compileall -q app && python -m pytest -q` | 361 passed, 2 skipped, 16 warnings |
| `python -m pytest -q tests/test_page04b_reports.py` | 4 passed |
| `node scripts/page04b-e2e.cjs` | 通过；Chromium 实测路由、四视口、三类预览报告；Console 0 errors |

## 浏览器证据

- `reports/page04b-e2e/1440/daily-report.png`：双栏工作台与完整正文。
- `reports/page04b-e2e/1024/report-center.png`：1024px 双栏。
- `reports/page04b-e2e/768/report-center.png`、`reports/page04b-e2e/390/report-list.png`：窄屏单列。
- `reports/page04b-e2e-results.json` 中四视口的 `overflow: true` 表示脚本断言 `scrollWidth <= clientWidth` 成立，即无页面级横向溢出。

## 未完成与风险

- 为避免改变隔离验收库中已有报告，未在浏览器点击真实归档；后端专项测试已覆盖软归档、默认隐藏、归档可查和越权拒绝。
- 报告生成入口尚未从来源批次页面直接接通，页面明确禁用并标记“生成入口待接通”，没有用刷新或静态内容伪装生成。
- `datetime.utcnow()` 在归档 API 产生一条弃用 warning，后续应独立替换为时区感知 UTC。
