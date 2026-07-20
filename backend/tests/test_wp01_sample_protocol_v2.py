from datetime import date, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.services.return_protocol_v2 import rolling_samples


def test_rolling_window_metadata_and_insufficient_statistics_are_explicit():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    stock = Stock(symbol="600000", name="样本", market="A_SHARE", exchange="SH", status="ACTIVE")
    db.add(stock); db.flush()
    for index in range(12):
        value = 10 + index / 10
        db.add(DailyPrice(stock_id=stock.id, trade_date=date(2026, 1, 1) + timedelta(days=index), open=value, high=value, low=value, close=value))
    db.commit()
    sample = rolling_samples(db, stock.id, date(2026, 2, 1), "T+3")
    assert sample["raw_window_count"] == 9
    assert sample["valid_sample_count"] == 9
    assert sample["overlapping_sample_count"] > 0
    assert sample["independent_batch_count"] == 0
    assert sample["maturity_status"] == "insufficient"
    assert sample["return_p20"] is None and sample["up_ratio"] is None
