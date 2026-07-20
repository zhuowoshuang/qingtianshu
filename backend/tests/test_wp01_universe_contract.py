from datetime import date

from app.services.data_contracts import coverage_payload


def test_coverage_contract_has_named_universe_and_null_zero_denominator():
    payload = coverage_payload(numerator=0, denominator=0, universe_name="metric_eligible_universe", data_as_of=None)
    assert payload["ratio"] is None
    assert payload["numerator"] == 0 and payload["denominator"] == 0
    assert payload["universe_name"] == "metric_eligible_universe"


def test_market_data_failure_does_not_change_eligible_denominator():
    payload = coverage_payload(numerator=5518, denominator=5521, universe_name="cutoff_eligible_universe", data_as_of=date(2026, 7, 15), reason_breakdown={"missing_cutoff_bar": 3})
    assert payload["denominator"] == 5521
    assert payload["missing_count"] == 3
    assert payload["ratio"] == 5518 / 5521
