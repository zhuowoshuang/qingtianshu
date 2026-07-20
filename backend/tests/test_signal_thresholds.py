"""信号阈值固化测试

锁定 determine_signal_type 各信号类型的边界值，防止后续误调阈值。
阈值来源：2026-07 行情驱动评分分布校准（详见 reports/signal_threshold_calibration.md）。
若需调整阈值，应同步更新本测试与 reports/signal_threshold_calibration.md 的校准证据。
"""
from app.services.signal import determine_signal_type, _data_confidence


def _score(total, quality=10, valuation=8, growth=8, trend=8, risk=5):
    """构造评分对象（默认各维度给中等值，避免触发 data_confidence gate）。"""
    return type(
        "S",
        (),
        {
            "total_score": total,
            "quality_score": quality,
            "valuation_score": valuation,
            "growth_score": growth,
            "trend_score": trend,
            "risk_score": risk,
            "calculation_mode": "full_fundamental",
        },
    )()


class TestBuyThreshold:
    """BUY 信号阈值固化（total>=44 且 trend>=5 且 quality>=8 或 valuation>=6 或 trend>=10）。"""

    def test_boundary_44_with_trend5_quality8_is_buy(self):
        """44 + trend5 + quality8 = BUY 边界值（恰好达标）。"""
        sig, _, _ = determine_signal_type(_score(44, quality=8, trend=5))
        assert sig == "BUY"

    def test_below_44_not_buy(self):
        """43 分不达 BUY 阈值（落入 ADD 或 WATCH）。"""
        sig, _, _ = determine_signal_type(_score(43, quality=8, trend=5))
        assert sig != "BUY"

    def test_trend_below_5_not_buy(self):
        """trend=4 不达 BUY 阈值。"""
        sig, _, _ = determine_signal_type(_score(50, quality=20, trend=4))
        assert sig != "BUY"

    def test_no_quality_no_valuation_no_trend10_not_buy(self):
        """三者皆不达（quality<8 且 valuation<6 且 trend<10）不判 BUY。"""
        sig, _, _ = determine_signal_type(_score(44, quality=7, valuation=5, trend=9))
        assert sig != "BUY"


class TestAddThreshold:
    """ADD 信号阈值固化（total>=36 且 trend>=4）。"""

    def test_boundary_36_with_trend4_is_add(self):
        sig, _, _ = determine_signal_type(_score(36, quality=10, trend=4))
        assert sig == "ADD"

    def test_below_36_not_add(self):
        sig, _, _ = determine_signal_type(_score(35, quality=10, trend=4))
        assert sig != "ADD"

    def test_trend_below_4_not_add(self):
        sig, _, _ = determine_signal_type(_score(40, quality=10, trend=3))
        assert sig != "ADD"


class TestWatchThreshold:
    """WATCH 信号阈值固化（total>=26，且未达 BUY/ADD 阈值）。"""

    def test_boundary_26_is_watch(self):
        sig, _, _ = determine_signal_type(_score(26, quality=10, trend=3))
        assert sig == "WATCH"

    def test_below_26_falls_to_reduce_or_data_insufficient(self):
        """25 分不达 WATCH 阈值，落入 REDUCE 或 DATA_INSUFFICIENT（取决于可信度）。"""
        sig, _, _ = determine_signal_type(_score(25, quality=10, trend=3))
        assert sig in ("REDUCE", "DATA_INSUFFICIENT")


class TestReduceThreshold:
    """REDUCE 信号阈值固化（total>=22 且 confidence>=0.40）。"""

    def test_boundary_22_is_reduce(self):
        sig, _, _ = determine_signal_type(_score(22, quality=10, trend=3, valuation=8, growth=8, risk=3))
        assert sig == "REDUCE"

    def test_below_22_not_reduce(self):
        sig, _, _ = determine_signal_type(_score(21, quality=10, trend=3, valuation=8, growth=8, risk=3))
        assert sig != "REDUCE"


class TestSellThreshold:
    """SELL 信号阈值固化（未达以上任何阈值，且 confidence>=0.40）。"""

    def test_low_score_with_sufficient_confidence_is_sell(self):
        """21 分 + 充足可信度 = SELL。"""
        sig, _, _ = determine_signal_type(_score(21, quality=10, trend=3, valuation=8, growth=8, risk=3))
        assert sig == "SELL"


class TestDataInsufficientGate:
    """数据质量 gate 阈值固化（confidence<0.40 → DATA_INSUFFICIENT）。"""

    def test_low_confidence_returns_data_insufficient(self):
        """大量维度=0 导致可信度<0.40，应判 DATA_INSUFFICIENT 而非 SELL/REDUCE。"""
        score = _score(15, quality=0, valuation=0, growth=0, trend=0, risk=0)
        assert _data_confidence(score) < 0.40
        sig, _, _ = determine_signal_type(score)
        assert sig == "DATA_INSUFFICIENT"

    def test_high_confidence_does_not_trigger_data_insufficient(self):
        """可信度>=0.40 时不触发 DATA_INSUFFICIENT。"""
        score = _score(20, quality=10, valuation=8, growth=8, trend=8, risk=5)
        assert _data_confidence(score) >= 0.40
        sig, _, _ = determine_signal_type(score)
        assert sig != "DATA_INSUFFICIENT"
