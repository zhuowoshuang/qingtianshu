"""Create a repeatable isolated database for PAGE-01B API/browser acceptance.

It uses ORM models and the candidate service; it never writes to the user DB.
"""
from __future__ import annotations

import os
import sqlite3
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "backend")))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.auth import hash_password
from app.db.base import Base
import app.models  # noqa: F401
from app.models.candidate import CandidateBatch, CandidateItem, HorizonScenario
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.user import User
from app.services.candidate_loop import generate_candidate_batch


def trading_days(start: date, end: date) -> list[date]:
    """Fixture calendar: weekdays only, explicitly persisted as trading bars."""
    values: list[date] = []
    current = start
    while current <= end:
        if current.weekday() < 5:
            values.append(current)
        current += timedelta(days=1)
    return values


def main() -> None:
    path = os.environ["PAGE01B_DB_PATH"]
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    # The caller must run `alembic upgrade head` first.  This script seeds only
    # through ORM models and services; it does not create production schema.
    if not os.path.exists(path):
        raise RuntimeError("PAGE01B_DB_PATH must be created by Alembic before seeding")
    db = sessionmaker(bind=engine)()
    user_a = User(username="page01_user_a", password_hash=hash_password("Page01Pass123"), display_name="PAGE01 User A", role="user")
    user_b = User(username="page01_user_b", password_hash=hash_password("Page01Pass123"), display_name="PAGE01 User B", role="user")
    db.add_all([user_a, user_b])
    # Optional local-auth copy keeps manual acceptance possible with an
    # existing account while all financial data and user actions remain in the
    # isolated database.  It never writes to the source database.
    source_users = os.environ.get("PAGE01_COPY_USERS_FROM")
    if source_users:
        source = sqlite3.connect(source_users)
        source.row_factory = sqlite3.Row
        for row in source.execute("select username, phone, user_id, password_hash, display_name, email, role, status, is_active from users"):
            if row["username"] in {"page01_user_a", "page01_user_b"}:
                continue
            db.add(User(username=row["username"], phone=row["phone"], user_id=row["user_id"], password_hash=row["password_hash"], display_name=row["display_name"], email=row["email"], role=row["role"], status=row["status"], is_active=row["is_active"]))
        source.close()
    start = date(2025, 10, 1)
    dates = trading_days(start, date(2026, 7, 14))
    sectors = ["电子", "通信", "医药", "消费", "机械", "新能源"]
    for index, sector in enumerate(sectors):
        stock = Stock(symbol=f"60{index:04d}", name=f"验收样本{index + 1}", market="A_SHARE", exchange="SH", industry=sector, sector=sector, status="ACTIVE")
        db.add(stock); db.flush()
        # Ends on 2026-07-14.  The 2026-07-14 close-confirmed batch has a
        # pending next-open outcome; the 2026-07-10 replay can use the
        # persisted 2026-07-13 open without future regeneration.
        for offset, trade_date in enumerate(dates):
            value = 100 + index + offset * (0.12 + index * 0.01)
            db.add(DailyPrice(stock_id=stock.id, trade_date=trade_date, open=value, high=value + 1, low=value - 1, close=value + 0.2, pre_close=value - 0.1, volume=1_000_000, turnover=(1_000_000 - index * 50_000) * value))
        for score_date in (date(2026, 7, 10), date(2026, 7, 14)):
            db.add(StockScore(stock_id=stock.id, score_date=score_date, total_score=92 - index, quality_score=25, valuation_score=16, growth_score=16, trend_score=18, risk_score=8, rating="WATCH", score_source="real_calculated", calculation_mode="price_driven", completeness_score=0.7))
    db.commit()
    historical = generate_candidate_batch(db, date(2026, 7, 10), "concentrated", batch_type="historical_replay")
    current = generate_candidate_batch(db, date(2026, 7, 14), "concentrated", batch_type="close_confirmed")
    diversified = generate_candidate_batch(db, date(2026, 7, 14), "diversified", batch_type="close_confirmed")
    print({"user_a": user_a.username, "historical_batch": historical["id"], "current_batch": current["id"], "diversified_batch": diversified["id"]})


if __name__ == "__main__":
    main()
