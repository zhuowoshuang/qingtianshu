from datetime import date

from app.services.data_contracts import SnapshotAlignmentStatus, alignment_status


def test_alignment_reports_partial_when_valid_sources_have_different_as_of_dates():
    status = alignment_status(market_data_as_of=date(2026, 7, 15), financial_data_as_of=date(2026, 7, 10), valuation_data_as_of=date(2026, 7, 7), score_data_as_of=date(2026, 7, 15))
    assert status == SnapshotAlignmentStatus.PARTIALLY_ALIGNED


def test_missing_market_or_score_is_inconsistent():
    assert alignment_status(market_data_as_of=None, financial_data_as_of=None, valuation_data_as_of=None, score_data_as_of=date(2026, 7, 15)) == SnapshotAlignmentStatus.INCONSISTENT
