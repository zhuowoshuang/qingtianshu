from sqlalchemy import Boolean, Column, Date, DateTime, Index, Integer, String, UniqueConstraint, func

from app.db.base import Base


class AShareUniverseSnapshot(Base):
    """Versioned eligibility fact for one A-share security and cutoff date."""

    __tablename__ = "a_share_universe_snapshots"
    __table_args__ = (
        UniqueConstraint("snapshot_date", "symbol", name="uq_a_share_universe_snapshot_symbol"),
        Index("ix_a_share_universe_snapshot_eligible", "snapshot_date", "cutoff_eligible"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    snapshot_date = Column(Date, nullable=False, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    stock_name = Column(String(100), nullable=True)
    official_status = Column(String(30), nullable=False)
    security_type = Column(String(30), nullable=False)
    market = Column(String(20), nullable=False, default="A_SHARE")
    exchange = Column(String(10), nullable=True)
    listing_date = Column(Date, nullable=True)
    cutoff_eligible = Column(Boolean, nullable=False, default=False)
    data_provider_symbol = Column(String(40), nullable=True)
    mapping_status = Column(String(30), nullable=False, default="mapped")
    source_name = Column(String(100), nullable=False)
    source_as_of = Column(DateTime, nullable=False, server_default=func.now())
    exclusion_reason = Column(String(160), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class TradingCalendarSession(Base):
    """Provider-confirmed A-share market session; never inferred from weekdays."""

    __tablename__ = "trading_calendar_sessions"
    __table_args__ = (
        UniqueConstraint("market", "session_date", name="uq_trading_calendar_market_date"),
        Index("ix_trading_calendar_open_date", "market", "is_open", "session_date"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    market = Column(String(20), nullable=False, default="A_SHARE")
    session_date = Column(Date, nullable=False, index=True)
    is_open = Column(Boolean, nullable=False)
    session_status = Column(String(30), nullable=False, default="confirmed_open")
    source_name = Column(String(100), nullable=False)
    source_as_of = Column(DateTime, nullable=False, server_default=func.now())
    created_at = Column(DateTime, nullable=False, server_default=func.now())
