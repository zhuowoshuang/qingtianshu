from app.services.data_credibility import state_payload


def test_insufficient_data_has_no_confidence_or_fake_zero():
    payload = state_payload(calculation_mode="insufficient", completeness_score=0.25, missing_fields=["pe"])
    assert payload["data_status"] == "insufficient"
    assert payload["confidence"] is None
    assert payload["coverage"] == 0.25


def test_complete_and_unavailable_use_shared_status_vocabulary():
    assert state_payload(calculation_mode="full_fundamental")["data_status"] == "complete"
    assert state_payload(calculation_mode="full_fundamental", error=True)["data_status"] == "unavailable"
