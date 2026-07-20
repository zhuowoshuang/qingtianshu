# 清数智算 Round 3A 候选闭环验收

## 状态

`partially_completed`。候选四表、规则服务、历史情景接口、候选页面、回测整体摘要和三类研究报告入口已实现；前端验证通过。后端运行时缺少 SQLAlchemy/Alembic/pytest 可执行依赖，未能执行迁移、隔离数据库测试、真实 API 生成和浏览器验收，因此不宣称候选或收益结果已验证。

## 已实现

- `candidate_batches`、`candidate_items`、`horizon_scenarios`、`realized_outcomes` 通过版本化迁移新增，迁移包含 downgrade。
- 候选仅使用 A 股、正式评分和已有日线；流动性分位数低于 20% 的截面被过滤，最多返回 5 只，不足时返回真实数量和原因。
- 支持 `concentrated` 与 `diversified` 两种组合模式。
- 历史情景按研究日之前的日线样本计算，样本少于 30 时不输出上涨/下跌概率。
- 实际结果使用 T+1 开盘，缺少后续数据保持 `pending`；T+1 VWAP 明确不可用。
- 没有外部催化证据时使用固定透明说明，不生成新闻或利好。
- `/candidates` 支持当前批次、历史日期回放、候选摘要、每日候选报告和策略整体回测报告入口。

## 已验证

- 前端 `npm.cmd run typecheck`：退出码 0。
- 前端 `npm.cmd test -- --run`：2 个文件、8 个测试通过。
- 前端 `npm.cmd run lint`：退出码 0，5 个既有/新增 hook 或图片优化 warning。
- 前端 `npm.cmd run build:production`：退出码 0，build 清单包含 `/candidates`。
- 后端 `compileall`：退出码 0。
- 迁移脚本静态检查：revision `5e6f708192a3`，down_revision `4d5e6f708192`，upgrade/downgrade 均存在。

## 未验证与阻塞

- 当前执行环境的捆绑 Python 无 SQLAlchemy 和 pytest；系统 Python 执行被策略拒绝，无法运行 Alembic、pytest 或导入服务进行隔离数据库测试。
- 未对原始生产数据库执行迁移或生成候选，故没有可诚实填写的当前候选 5 只、情景分位数、策略收益和历史回放样本。
- 未启动后端并进行真实登录浏览器验收，1440/1024/390 视口、Console、Network 和横向溢出均未验证。
- `benchmark_outperform_ratio` 和 `industry_outperform_ratio` 已在服务中按已有 A 股日线聚合计算，但没有运行时数据证据，不能将其记为已验收结果。

## 口径声明

当前算法名称为“多因子规则加权策略”；收益字段名称为“历史相同条件收益情景”。代码未接入机器学习、QMT、自动下单或策略商城，也未把规则分数映射为上涨概率。
