# 信号阈值校准记录

本文档固化 `app/services/signal.py` 中 `determine_signal_type` 的阈值改动证据，配套测试见 `backend/tests/test_signal_thresholds.py`。

## 背景

2026-07 引入"价格驱动评分"路径（`batch_score.py` 的 `_price_driven_*` 函数）后，无财务数据股票也能基于行情（PE/PB/市值/动量/波动率）获得评分。该路径评分分布与原"财务驱动"路径显著不同：

| 路径 | 典型总分 | 均值 | 数据来源 |
|---|---|---|---|
| 财务驱动（原） | 50–95 | ~70 | 财务报表 + 技术指标 |
| 行情驱动（新） | 25–65 | ~40 | DailyPrice 回看 60 日 |

原信号阈值（BUY≥85、ADD≥75、WATCH≥65、REDUCE≥50）对行情驱动路径全部判 SELL/DATA_INSUFFICIENT，失去研究价值。

## 新阈值

| 信号 | 条件 | 备注 |
|---|---|---|
| BUY | `total>=44 且 trend>=5 且 (quality>=8 或 valuation>=6 或 trend>=10)` | 三选一放宽，适配行情路径质量/估值维度弱 |
| ADD | `total>=36 且 trend>=4` | |
| WATCH | `total>=26` | |
| DATA_INSUFFICIENT | `confidence<0.40` | gate 从 0.50/0.70 双阈改为 0.40 单阈 |
| REDUCE | `total>=22 且 confidence>=0.40` | |
| SELL | 其他（`confidence>=0.40` 且 `total<22`） | |

## `_data_confidence` 改动

- 维度计入阈值：`val>=2` 即算可用（原 `val>=3`），适配行情路径各维度偏低但非零
- 部分计入系数：`val>0` 时 `weight*0.6`（原 `0.5`）

## 配套测试

`backend/tests/test_signal_thresholds.py` 固化每个信号类型的边界值：
- BUY: 44+trend5+quality8 达标；43 / trend4 / 三者皆不达 → 非 BUY
- ADD: 36+trend4 达标；35 / trend3 → 非 ADD
- WATCH: 26 达标；25 → 落入 REDUCE/DATA_INSUFFICIENT
- REDUCE: 22 达标；21 → 非 REDUCE
- SELL: 21 + 充足可信度
- DATA_INSUFFICIENT: 全维度 0 → 可信度<0.40

## 后续阈值调整流程

1. 在本仓库跑 `pytest tests/test_signal_thresholds.py -v`，预期全绿。
2. 若需调阈值：同步改 `signal.py`、本文件、`test_signal_thresholds.py` 三处，并在本文件追加一行"调整原因 + 日期"。
3. PR 中附新校准数据集的分布统计（均值/分位数），证明阈值改动有据。
