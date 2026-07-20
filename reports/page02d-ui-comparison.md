# PAGE-02D UI 对比

参考图要求的标题区、A 股搜索、紧凑摘要栏、六个分类页签、添加/批量/筛选操作、规则提示、九列表格、最近变更和研究规则说明均已在 `research-list` 实现。

实现原则：真实 API 有研究项时使用真实 API；在 `isolated_acceptance`、`development` 或 `test` 中，真实 API 成功但当前用户为空时进入前端预览；`?preview=1` 可强制验收。生产构建环境固定为 `production`，不会进入预览分支。

预览数据来自 `frontend/src/features/research-list/preview-data.ts`，不通过 API 客户端、不写入数据库、不计入策略绩效、报告、跟踪或真实用户统计。页面顶部显示“预览模式｜当前数据仅用于页面结构验收，不写入正式数据”。
