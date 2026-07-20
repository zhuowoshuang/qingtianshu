# PAGE-04C 当前差距复核

复核时间：2026-07-15。范围仅限 `/reports`、其报告 API 客户端、报告软归档操作，以及两项阻塞全量回归的信号语义测试。

## 证据路径

| 项目 | 路径 | 复核结论 |
| --- | --- | --- |
| 目标参考图 | `C:\\Users\\dazhu\\AppData\\Local\\Temp\\codex-clipboard-b2a6907d-eb4c-4c8a-9fdf-7f12fcbf0ffa.png` | 左侧紧凑管理栏与右侧阅读器在桌面端同时可见，列表卡片和正文均有完整内容。 |
| 当前预览截图 | `reports/page04b-e2e/1440/daily-report.png` | 预览样本可读，但列表筛选纵向堆叠、阅读器在 1440px 下落到下一行，未形成工作台。 |
| 当前路由 | `frontend/src/app/reports/page.tsx` | `/reports`；仅在 development/test/isolated_acceptance 且显式 `?preview=1` 时加载受控预览数据。 |
| 当前工作区组件 | `frontend/src/features/reports/ReportCenterView.tsx` | 采用 `xl:grid-cols-[minmax(330px,0.46fr)_minmax(0,1fr)]`，导致 1440px 仍可能单列；无前端归档或“已归档”筛选。 |
| 当前预览数据 | `frontend/src/features/reports/preview-data.ts` | 仅 4 条、正文为同一简短通用模板，不能呈现目标图所需的完整阅读器。 |
| 当前报告 API | `backend/app/api/reports.py`、`frontend/src/lib/api.ts` | 列表已支持 `archived`，后端 DELETE 已软归档；前端尚未调用归档 API。 |
| 顶部搜索 | `frontend/src/components/TopSearch.tsx` | 报告页未传入 A 股专用 placeholder，回退到翻译中的“（A股+港股）”。 |
| 全量后端失败 | `backend/tests/test_scoring_credibility_contract.py` | `determine_signal_type` 在高分判断前未拦截 `insufficient` 与 `price_driven`，两项均错误返回 BUY。 |

## 对照与修改方案

| 目标图 | 当前实现/截图 | 本轮修改 |
| --- | --- | --- |
| 1440px 左列表 + 右阅读器 | `xl` 才尝试两列，左栏筛选占满一行，阅读器被挤至下方 | 在 `lg` 起使用 `minmax(300px,360px) minmax(0,1fr)`；筛选改为紧凑纵向管理栏。 |
| 紧凑数据栏 | 四段文字直接相连，生成口径过长 | 改为短标签、分隔符和受控数据截止展示。 |
| 完整报告卡片与正文 | 预览只有 4 条且正文通用 | 增加三类受控样本及分类正文；样本只在显式预览路径使用。 |
| A 股范围 | 报告页顶栏显示“（A股+港股）” | 向共享搜索传递 A 股专用 placeholder；搜索请求仍按 A 股过滤。 |
| 已归档筛选与归档操作 | 后端具备、前端未接通 | 在 URL 中维护 `archived=1`，前端按状态重新请求；阅读器调用真实软归档接口并刷新列表。 |
| 正式无数据诚实 | 正式无数据时布局退化为两块大空白 | 保留两栏框架，左侧明确无数据，右侧提示从持久化报告读取或生成。 |
| 信号可信度 | `price_driven`/`insufficient` 可能产生 BUY | 在正式信号阈值之前做 calculation_mode 可信度门禁。 |

## 本轮保留与不实现

保留现有三类报告、报告详情路由、PDF 导出、服务端快照语义和后端软归档迁移。本轮不新增三步生成表单、不扩展报告类型、不修改“我的跟踪”、不展示港股，也不把预览数据写入正式数据库。
