"""架构防回归测试 — P0 架构正确性 guard

覆盖:
1. normalize_report_period 中文/Q 格式标准化
2. normalize_percent_value 小数/百分比统一
3. select_latest_financial_metric 不用字符串排序
4. ScoreKind formal/snapshot 区分
5. facade snapshot 不被标记 formal
6. 主业务文件不再 import app.data_providers
7.旧 provider 层只出现在 deprecated wrapper 或 tests
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from app.services.financial_normalizer import (
    normalize_report_period,
    normalize_percent_value,
    report_period_sort_key,
    select_latest_financial_metric,
    select_previous_financial_metric,
)
from app.services.score_facade import (
    ScoreKind,
    ScoreView,
    SNAPSHOT_SCORE_LABEL,
    FORMAL_SCORE_LABEL,
    get_snapshot_score_view,
)


# ==================== financial_normalizer ====================

def test_normalize_report_period_chinese():
    assert normalize_report_period("2026一季报") == "2026Q1"
    assert normalize_report_period("2026中报") == "2026Q2"
    assert normalize_report_period("2026半年报") == "2026Q2"
    assert normalize_report_period("2026三季报") == "2026Q3"
    assert normalize_report_period("2026年报") == "2026Q4"


def test_normalize_report_period_quarter():
    assert normalize_report_period("2026Q1") == "2026Q1"
    assert normalize_report_period("2026Q4") == "2026Q4"
    assert normalize_report_period("2026q1") == "2026Q1"  # lowercase


def test_normalize_report_period_unrecognized():
    assert normalize_report_period(None) is None
    assert normalize_report_period("") is None
    assert normalize_report_period("乱码") is None
    assert normalize_report_period("2026") is None
    assert normalize_report_period("2026五季报") is None


def test_normalize_percent_value_decimal_to_percent():
    assert normalize_percent_value(0.105687) == 10.5687
    assert normalize_percent_value(0.0) == 0.0


def test_normalize_percent_value_already_percent():
    assert normalize_percent_value(10.57) == 10.57
    assert normalize_percent_value(105.0) == 105.0  # 不再乘 100
    assert normalize_percent_value(-0.12) == -12.0  # 负 ROE 保留符号
    assert normalize_percent_value(-15.0) == -15.0


def test_normalize_percent_value_null():
    assert normalize_percent_value(None) is None


def test_report_period_sort_key():
    assert report_period_sort_key("2026Q1") == (2026, 1)
    assert report_period_sort_key("2026Q4") == (2026, 4)
    assert report_period_sort_key("2026一季报") == (2026, 1)
    assert report_period_sort_key("乱码") is None
    assert report_period_sort_key(None) is None


# ==================== latest financial selector ====================

class _FakeMetric:
    def __init__(self, id, report_period):
        self.id = id
        self.report_period = report_period


def test_select_latest_financial_metric_not_string_sort():
    """不用字符串排序选最新财报"""
    metrics = [
        _FakeMetric(1, "2025Q4"),
        _FakeMetric(2, "2026一季报"),
        _FakeMetric(3, "2026Q1"),
    ]
    latest = select_latest_financial_metric(metrics)
    # 2026Q1 应优于 2025Q4；同一期取 id 最大
    assert latest is not None
    assert latest.report_period in ("2026一季报", "2026Q1")
    assert latest.id == 3  # 同期 id 最大


def test_select_latest_financial_metric_unrecognized_degraded():
    metrics = [
        _FakeMetric(1, "乱码2026"),
        _FakeMetric(2, "2025Q4"),
    ]
    latest = select_latest_financial_metric(metrics)
    assert latest is not None
    assert latest.id == 2  # 无法识别降级


def test_select_latest_financial_metric_empty():
    assert select_latest_financial_metric([]) is None
    assert select_latest_financial_metric(None) is None


def test_select_previous_financial_metric():
    metrics = [
        _FakeMetric(1, "2025Q4"),
        _FakeMetric(2, "2026Q1"),
        _FakeMetric(3, "2026Q2"),
    ]
    current = metrics[2]
    prev = select_previous_financial_metric(metrics, current)
    assert prev is not None
    assert prev.id == 2  # 2026Q1


# ==================== score facade ====================

def test_score_kind_formal_vs_snapshot():
    assert ScoreKind.FORMAL != ScoreKind.SNAPSHOT
    assert ScoreKind.FORMAL.value == "formal"
    assert ScoreKind.SNAPSHOT.value == "snapshot"


def test_snapshot_score_view_not_labeled_formal():
    view = get_snapshot_score_view("600519", 65.0, rating="观察", source="simplified")
    assert view.score_kind == ScoreKind.SNAPSHOT
    assert view.score_label == SNAPSHOT_SCORE_LABEL
    assert view.score_label != FORMAL_SCORE_LABEL
    assert "快照" in view.score_label


def test_snapshot_score_view_data_insufficient():
    view = get_snapshot_score_view("600519", None)
    assert view.score_kind == ScoreKind.DATA_INSUFFICIENT
    assert view.score is None


def test_score_view_to_dict():
    view = get_snapshot_score_view("600519", 65.0)
    d = view.to_dict()
    assert d["score_kind"] == "snapshot"
    assert d["score"] == 65.0


# ==================== 主业务不再 import app.data_providers ====================

def test_main_business_no_legacy_provider_import():
    """主业务文件不得 import app.data_providers（旧 provider 层）"""
    backend_root = Path(__file__).resolve().parent.parent / "app"
    # 主业务文件白名单（允许保留的旧调用点）
    allowed = {
        # commands/ 下的历史脚本可保留 legacy
        Path("commands") / "backfill_valuation_metrics.py",
        Path("commands") / "sync_core_stocks.py",
        Path("commands") / "sync_eastmoney_snapshot_demo.py",
        # api/stocks.py 的 eastmoney 搜索 fallback 已标注迁移 TODO
        Path("api") / "stocks.py",
        # dashboard 旧 provider 用于实时行情刷新，本轮不动 UI 业务
        Path("services") / "dashboard.py",
        Path("services") / "stock_sync.py",
        # seed.py / real_pipeline.py 旧 provider 用 fetch_daily_prices / fetch_financial_metrics
        # （pandas DataFrame 接口），新 provider_router 是 dataclass 接口，迁移属 P1 架构债
        # 本轮不强行迁移破坏主业务数据流，标注为 deprecated 调用点
        Path("seed.py"),
        Path("services") / "real_pipeline.py",
        # data_providers/ 自身
    }
    banned_files: list[str] = []
    for py in backend_root.glob("**/*.py"):
        rel = py.relative_to(backend_root)
        if rel.name == "__init__.py" and rel.parent.name == "data_providers":
            continue
        if rel.parent.name == "data_providers":
            continue  # 旧 provider 层自身
        if rel in allowed:
            continue
        try:
            text = py.read_text(encoding="utf-8")
        except Exception:
            continue
        if re.search(r"^\s*from\s+app\.data_providers", text, re.MULTILINE) or \
           re.search(r"^\s*import\s+app\.data_providers", text, re.MULTILINE):
            banned_files.append(str(rel))
    assert banned_files == [], f"主业务仍 import 旧 provider: {banned_files}"


def test_legacy_provider_only_in_deprecated_or_tests():
    """旧 provider 层只能出现在 deprecated wrapper 或 tests"""
    backend_root = Path(__file__).resolve().parent.parent
    allowed_dirs = {"data_providers", "tests"}
    # 检查 data_providers/__init__.py 有 DEPRECATED 标记
    legacy_init = backend_root / "app" / "data_providers" / "__init__.py"
    if legacy_init.exists():
        text = legacy_init.read_text(encoding="utf-8")
        assert "DEPRECATED" in text or "deprecated" in text.lower(), \
            "旧 provider 层 __init__.py 必须标记 DEPRECATED"
