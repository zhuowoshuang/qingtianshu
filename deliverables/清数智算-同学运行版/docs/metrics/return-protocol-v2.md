# 收益协议 V2

协议版本：`v2`；可执行入场：`T_PLUS_1_OPEN`。

- 隔夜跳空表现（内部兼容标识 `NEXT_OPEN`）：`open(T+1) / close(T) - 1`。它是信号隔夜价格变化，不是用户开盘后可获得收益。
- 次日盘中表现（`T+1_INTRADAY`）：`close(T+1) / open(T+1) - 1`。
- 持有3日：`close(T+3) / open(T+1) - 1`。
- 持有5日：`close(T+5) / open(T+1) - 1`。
- 持有10日：`close(T+10) / open(T+1) - 1`。

T、T+1、T+3、T+5和T+10全部由 `trading_calendar_sessions` 的提供方确认开市日确定，不使用工作日猜测。停牌不改变市场目标日，但个股目标日行情缺失时结果为 `pending_backfill`；尚未到目标日为 `not_matured`。

V2记录保存 `return_protocol_version=v2`、`entry_method=T_PLUS_1_OPEN`、`sample_protocol_version`、`target_date`、`data_as_of` 和 `calculation_generated_at`。旧记录保留为 `legacy_v1` 且 `comparable_to_v2=false`，不得原地覆盖历史报告或快照。

旧市场/行业代理使用截面平均价格水平之比，不具备指数收益含义，已标记 `legacy_average_price_proxy_disabled`。V2的市场和行业基准状态均为 `unavailable`，不计算虚假超额收益。
