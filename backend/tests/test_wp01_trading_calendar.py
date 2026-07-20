from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.data_contract import TradingCalendarSession
from app.services.trading_calendar import target_dates


def test_calendar_skips_weekend_and_holiday_sessions():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    for value in (date(2026, 9, 30), date(2026, 10, 9), date(2026, 10, 12), date(2026, 10, 13), date(2026, 10, 14), date(2026, 10, 15), date(2026, 10, 16), date(2026, 10, 19), date(2026, 10, 20), date(2026, 10, 21), date(2026, 10, 22)):
        db.add(TradingCalendarSession(market="A_SHARE", session_date=value, is_open=True, session_status="provider_confirmed_open", source_name="test_exchange_calendar"))
    db.commit()
    targets = target_dates(db, date(2026, 9, 30))
    assert targets["T+1"] == date(2026, 10, 9)
    assert targets["T+3"] == date(2026, 10, 13)
    assert targets["T+5"] == date(2026, 10, 15)
    assert targets["T+10"] == date(2026, 10, 22)
