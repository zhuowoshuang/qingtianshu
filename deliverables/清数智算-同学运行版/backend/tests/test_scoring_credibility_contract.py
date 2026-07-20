from datetime import date
from types import SimpleNamespace

from app.services.data_credibility import classify_calculation_mode
from app.services.signal import determine_signal_type


def test_financial_complete_is_full_fundamental():
    mode, completeness, missing = classify_calculation_mode(
        score_source="real_calculated", has_price=True, has_financial=True,
        has_technical=True, has_valuation=True, has_complete_fundamental=True,
    )
    assert mode == "full_fundamental"
    assert completeness == 1.0
    assert missing == []


def test_price_only_is_price_driven():
    mode, completeness, missing = classify_calculation_mode(
        score_source="real_calculated", has_price=True, has_financial=False,
        has_technical=True, has_valuation=False,
    )
    assert mode == "price_driven"
    assert completeness is not None and completeness < 1
    assert "financial" in missing


def test_insufficient_score_does_not_create_formal_signal():
    score = SimpleNamespace(
        calculation_mode="insufficient", total_score=95, trend_score=20,
        quality_score=30, valuation_score=20, growth_score=20, risk_score=10,
    )
    signal, strength, _ = determine_signal_type(score)
    assert signal == "DATA_INSUFFICIENT"
    assert strength == 0


def test_price_driven_signal_is_data_insufficient():
    score = SimpleNamespace(
        calculation_mode="price_driven", total_score=95, trend_score=20,
        quality_score=30, valuation_score=20, growth_score=20, risk_score=10,
    )
    signal, _, _ = determine_signal_type(score)
    assert signal == "DATA_INSUFFICIENT"
