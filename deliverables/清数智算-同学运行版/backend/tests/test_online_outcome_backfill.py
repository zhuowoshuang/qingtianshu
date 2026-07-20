from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.candidate import CandidateBatch, CandidateItem, RealizedOutcome
from app.models.data_contract import TradingCalendarSession
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.services.outcome_backfill import backfill_v2_outcomes


def _db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_v2_backfill_advances_matured_rows_and_is_idempotent():
    db = _db()
    signal_date = date(2026, 7, 1)
    sessions = [signal_date + timedelta(days=index) for index in range(1, 12)]
    for session_date in sessions:
        db.add(TradingCalendarSession(
            market="A_SHARE", session_date=session_date, is_open=True,
            session_status="confirmed_open", source_name="test-calendar",
        ))
    stock = Stock(symbol="600000", name="浦发银行", market="A_SHARE", exchange="SH")
    db.add(stock); db.flush()
    db.add(DailyPrice(stock_id=stock.id, trade_date=signal_date, open=10, close=10, pre_close=9.9))
    for index, session_date in enumerate(sessions, start=1):
        db.add(DailyPrice(stock_id=stock.id, trade_date=session_date, open=10 + index * .1, close=10 + index * .2, pre_close=10))
    batch = CandidateBatch(research_date=signal_date, data_as_of=signal_date, strategy_version="open_gap_rules_v1", portfolio_mode="concentrated", status="ready")
    db.add(batch); db.flush()
    item = CandidateItem(batch_id=batch.id, symbol=stock.symbol, rank=1, qualification_status="qualified_candidate")
    db.add(item); db.flush()
    db.add(RealizedOutcome(
        candidate_item_id=item.id, horizon="T+3", entry_method="T_PLUS_1_OPEN",
        result_status="not_matured", return_protocol_version="v2",
    ))
    db.commit()

    first = backfill_v2_outcomes(db, data_as_of=sessions[2])
    outcome = db.query(RealizedOutcome).one()
    assert first["updated"] == 1
    assert outcome.result_status == "available"
    assert outcome.entry_date == sessions[0]
    assert outcome.exit_date == sessions[2]
    assert outcome.actual_return == pytest.approx((10.6 / 10.1) - 1)

    second = backfill_v2_outcomes(db, data_as_of=sessions[2])
    assert second["scanned"] == 0
    assert second["updated"] == 0


def test_legacy_pending_outcome_is_never_touched_by_v2_backfill():
    db = _db()
    stock = Stock(symbol="600001", name="测试股票", market="A_SHARE", exchange="SH")
    db.add(stock); db.flush()
    batch = CandidateBatch(research_date=date(2026, 7, 1), strategy_version="open_gap_rules_v1", portfolio_mode="concentrated", status="ready")
    db.add(batch); db.flush()
    item = CandidateItem(batch_id=batch.id, symbol=stock.symbol, rank=1)
    db.add(item); db.flush()
    db.add(RealizedOutcome(candidate_item_id=item.id, horizon="T+3", entry_method="T+1_open", result_status="pending", return_protocol_version="legacy_v1"))
    db.commit()

    result = backfill_v2_outcomes(db, data_as_of=date(2026, 7, 10))
    assert result["scanned"] == 0
    assert db.query(RealizedOutcome).one().result_status == "pending"


def test_non_matured_outcome_same_cutoff_is_not_counted_as_updated_twice():
    db = _db()
    signal_date = date(2026, 7, 1)
    sessions = [signal_date + timedelta(days=index) for index in range(1, 12)]
    for session_date in sessions:
        db.add(TradingCalendarSession(
            market="A_SHARE", session_date=session_date, is_open=True,
            session_status="confirmed_open", source_name="test-calendar",
        ))
    stock = Stock(symbol="600002", name="未到期样本", market="A_SHARE", exchange="SH")
    db.add(stock); db.flush()
    db.add(DailyPrice(stock_id=stock.id, trade_date=signal_date, open=10, close=10, pre_close=9.9))
    batch = CandidateBatch(research_date=signal_date, data_as_of=signal_date, strategy_version="open_gap_rules_v1", portfolio_mode="concentrated", status="ready")
    db.add(batch); db.flush()
    item = CandidateItem(batch_id=batch.id, symbol=stock.symbol, rank=1)
    db.add(item); db.flush()
    db.add(RealizedOutcome(
        candidate_item_id=item.id, horizon="T+10", entry_method="T_PLUS_1_OPEN",
        result_status="not_matured", data_as_of=signal_date,
        entry_date=sessions[0], exit_date=sessions[9], target_date=sessions[9],
        return_protocol_version="v2", sample_protocol_version="v2", comparable_to_v2=True,
        unavailable_reason="target_trading_session_not_matured",
    ))
    db.commit()

    first = backfill_v2_outcomes(db, data_as_of=signal_date)
    second = backfill_v2_outcomes(db, data_as_of=signal_date)

    assert first["updated"] == 1
    assert second["updated"] == 0
