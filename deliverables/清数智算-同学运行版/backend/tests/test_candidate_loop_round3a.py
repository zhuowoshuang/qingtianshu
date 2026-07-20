from datetime import date, datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.candidate import CandidateBatch, CandidateItem, HorizonScenario, RealizedOutcome
from app.models.daily_price import DailyPrice
from app.models.data_contract import TradingCalendarSession
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.services.candidate_loop import _next_target_open_date, generate_candidate_batch, resolve_display_candidate_batch


def _db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _seed(db, count=6, days=50):
    start = date(2024, 1, 1)
    for day in range(100):
        db.add(TradingCalendarSession(market="A_SHARE", session_date=start + timedelta(days=day), is_open=True, session_status="provider_confirmed_open", source_name="test_calendar"))
    for index in range(count):
        stock = Stock(symbol=f"60{index:04d}", name=f"样本{index}", market="A_SHARE", exchange="SH", industry=f"行业{index % 3}", sector=f"板块{index % 3}", status="ACTIVE")
        db.add(stock); db.flush()
        db.add(StockScore(stock_id=stock.id, score_date=date(2024, 2, 20), total_score=90 - index, quality_score=25, valuation_score=16, growth_score=16, trend_score=17, risk_score=8, rating="BUY", score_source="real_calculated", calculation_mode="price_driven", completeness_score=0.7))
        for day in range(days):
            close = 100 + day * 0.2 + index
            db.add(DailyPrice(stock_id=stock.id, trade_date=start + timedelta(days=day), open=close, high=close + 1, low=close - 1, close=close, pre_close=close - 0.1, volume=1000000, turnover=(1000000 - index * 100000) * close))
    db.commit()


def test_candidate_filters_bottom_liquidity_and_caps_at_five():
    db = _db(); _seed(db)
    batch = generate_candidate_batch(db, date(2024, 2, 20), "concentrated")
    assert len(batch["items"]) == 5
    assert all(item["liquidity_percentile_20d"] >= 0.2 for item in batch["items"])


def test_scenario_is_point_in_time_and_current_outcomes_are_pending():
    db = _db(); _seed(db, count=1)
    batch = generate_candidate_batch(db, date(2024, 2, 20), "concentrated")
    item = batch["items"][0]
    for scenario in item["scenarios"]:
        assert scenario["sample_end"] < date(2024, 2, 20)
    assert all(outcome["result_status"] == "not_matured" for outcome in item["realized_outcomes"])


def test_insufficient_historical_sample_has_no_probability():
    db = _db(); _seed(db, count=1, days=15)
    batch = generate_candidate_batch(db, date(2024, 2, 20), "concentrated")
    # A short history is a structure observation only; it must not become a
    # user-facing formal candidate merely so the page can display a card.
    assert batch["status"] == "no_qualified_candidates"
    assert batch["candidate_count"] == 0
    assert batch["items"] == []


def test_tradable_outcome_exits_on_named_t_plus_horizon_day():
    db = _db(); _seed(db, count=1, days=80)
    batch = generate_candidate_batch(db, date(2024, 2, 20), "concentrated")
    t3 = next(outcome for outcome in batch["items"][0]["realized_outcomes"] if outcome["horizon"] == "T+3")
    # Feb 21 is T+1 entry and Feb 23 is T+3 exit. The price series rises by
    # 0.2 each day, so the close/open return is deterministic.
    assert t3["entry_price"] == 110.2
    assert t3["exit_price"] == 110.6


def test_diversified_mode_covers_three_sectors_without_more_than_two_per_sector():
    db = _db(); _seed(db, count=6)
    batch = generate_candidate_batch(db, date(2024, 2, 20), "diversified")
    sectors = [item["sector"] for item in batch["items"]]
    assert len(set(sectors)) >= 3
    assert max(sectors.count(sector) for sector in set(sectors)) <= 2


def test_target_open_date_never_skips_an_unknown_weekday():
    # Tue 14 -> Thu 16 with no confirmed Wed bar must remain unknown.  The
    # resolver must not relabel Thursday as the signal's next session.
    assert _next_target_open_date(date(2026, 7, 14), datetime(2026, 7, 16, 8, 30), [date(2026, 7, 14)]) is None
    # No weekday inference is allowed without a provider-confirmed session.
    assert _next_target_open_date(date(2026, 7, 10), datetime(2026, 7, 13, 8, 30), [date(2026, 7, 10)]) is None
    # A persisted later bar is always the authoritative target session.
    assert _next_target_open_date(date(2026, 7, 14), datetime(2026, 7, 16, 8, 30), [date(2026, 7, 14), date(2026, 7, 15)]) == date(2026, 7, 15)


def test_fallback_batch_target_open_follows_displayed_signal_date():
    db = _db()
    for session_date in (date(2026, 7, 15), date(2026, 7, 16), date(2026, 7, 17)):
        db.add(TradingCalendarSession(market="A_SHARE", session_date=session_date, is_open=True, session_status="provider_confirmed_open", source_name="test_calendar"))
    db.add(CandidateBatch(
        research_date=date(2026, 7, 15), data_as_of=date(2026, 7, 15),
        batch_type="close_confirmed", strategy_version="open_gap_rules_v1",
        portfolio_mode="concentrated", status="ready", source_scope="A_SHARE",
        candidate_count=0,
    ))
    db.commit()

    payload = resolve_display_candidate_batch(
        db, portfolio_mode="concentrated", now_shanghai=datetime(2026, 7, 17, 10, 0),
    )

    assert payload["display_mode"] == "latest_available"
    assert payload["actual_signal_date"] == date(2026, 7, 15)
    assert payload["target_open_date"] == date(2026, 7, 16)
