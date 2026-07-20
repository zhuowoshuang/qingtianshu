from app.services.data_pipeline import decide_ingestion_state
from app.services.market_data_ingestion import BatchProviderResult


def test_provider_quota_failure_waits_for_bounded_retry():
    result = BatchProviderResult(
        ok=False,
        daily_rows=[],
        daily_basic_rows=[],
        error="quota exceeded",
        retryable=True,
        provider_state="waiting_provider",
    )

    decision = decide_ingestion_state(result, coverage=None)

    assert decision == {"status": "waiting_provider", "continue_pipeline": False, "retry": True}


def test_incomplete_cross_section_is_quality_blocked():
    result = BatchProviderResult(ok=True, daily_rows=[], daily_basic_rows=[])

    decision = decide_ingestion_state(result, coverage={"ratio": 0.979, "ready": False})

    assert decision == {"status": "partial", "continue_pipeline": False, "retry": True}


def test_complete_cross_section_can_continue_to_scoring():
    result = BatchProviderResult(ok=True, daily_rows=[], daily_basic_rows=[])

    decision = decide_ingestion_state(result, coverage={"ratio": 0.98, "ready": True})

    assert decision == {"status": "ready", "continue_pipeline": True, "retry": False}
