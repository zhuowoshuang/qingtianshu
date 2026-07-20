from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.models  # register all foreign-key targets
from app.api.tracking import CreateTrackingRequest, _ensure_research_item, _validate_references
from app.db.base import Base
from app.models.research_item import ResearchItem, ResearchItemSourceEvent
from app.models.stock import Stock


def _db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_tracking_creation_reuses_user_owned_research_item():
    db = _db(); stock = Stock(symbol="600000", name="浦发银行", market="A_SHARE", exchange="SH", status="ACTIVE")
    db.add(stock); db.flush()
    req = CreateTrackingRequest(symbol="600000", tracking_type="watch", planned_entry_condition="观察")
    first = _ensure_research_item(db, 1, req, stock)
    second = _ensure_research_item(db, 1, req, stock)
    assert first.id == second.id
    assert db.query(ResearchItem).count() == 1
    assert db.query(ResearchItemSourceEvent).count() == 1


def test_tracking_cannot_reference_another_users_research_item():
    import pytest
    from fastapi import HTTPException
    db = _db(); stock = Stock(symbol="600000", name="浦发银行", market="A_SHARE", exchange="SH", status="ACTIVE")
    db.add(stock); db.flush()
    foreign = ResearchItem(user_id=2, symbol="600000", source_type="user_added", research_status="observe", is_active=True)
    db.add(foreign); db.commit()
    req = CreateTrackingRequest(symbol="600000", research_item_id=foreign.id)
    with pytest.raises(HTTPException) as error:
        _validate_references(db, 1, req)
    assert error.value.status_code == 422
