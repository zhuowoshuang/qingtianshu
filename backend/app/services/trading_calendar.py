from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.models.data_contract import TradingCalendarSession


class TradingCalendarUnavailable(RuntimeError):
    pass


def open_sessions(db: Session, *, after: date | None = None, through: date | None = None) -> list[date]:
    query = db.query(TradingCalendarSession.session_date).filter(
        TradingCalendarSession.market == "A_SHARE",
        TradingCalendarSession.is_open.is_(True),
    )
    if after is not None:
        query = query.filter(TradingCalendarSession.session_date > after)
    if through is not None:
        query = query.filter(TradingCalendarSession.session_date <= through)
    return [row[0] for row in query.order_by(TradingCalendarSession.session_date).all()]


def target_session(db: Session, signal_date: date, offset: int) -> date:
    if offset < 1:
        raise ValueError("offset must be >= 1")
    sessions = open_sessions(db, after=signal_date)
    if len(sessions) < offset:
        raise TradingCalendarUnavailable(f"A_SHARE calendar has no T+{offset} after {signal_date}")
    return sessions[offset - 1]


def target_dates(db: Session, signal_date: date) -> dict[str, date]:
    sessions = open_sessions(db, after=signal_date)
    if len(sessions) < 10:
        raise TradingCalendarUnavailable(f"A_SHARE calendar has fewer than ten sessions after {signal_date}")
    return {
        "T+1": sessions[0],
        "T+3": sessions[2],
        "T+5": sessions[4],
        "T+10": sessions[9],
    }
