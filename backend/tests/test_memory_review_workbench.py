from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import get_current_user
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.user import User


def _client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    db = factory()
    a = User(username="review-a", password_hash="x", display_name="A", role="user", is_active=True)
    b = User(username="review-b", password_hash="x", display_name="B", role="user", is_active=True)
    stock = Stock(symbol="600000", name="浦发银行", market="A_SHARE", exchange="SH", industry="银行")
    db.add_all([a, b, stock]); db.flush()
    for offset, close in enumerate([10.0, 10.2, 10.1, 10.4, 10.5, 10.6]):
        db.add(DailyPrice(stock_id=stock.id, trade_date=date.today() - timedelta(days=6 - offset), open=close - 0.1, high=close + 0.2, low=close - 0.2, close=close, volume=1000 + offset, turnover=10000 + offset))
    db.commit(); db.refresh(a); db.refresh(b); db.close()
    current = {"id": a.id}

    def override_db():
        session = factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback(); raise
        finally:
            session.close()

    def override_user():
        session = factory()
        try: return session.get(User, current["id"])
        finally: session.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    return TestClient(app), current, a.id, b.id, engine


def _confirmed_memory(client: TestClient, text: str = "等待新的经营证据") -> dict:
    item = client.post("/api/memories/deep-draft", json={"original_text": text, "symbol": "600000", "stock_name": "浦发银行", "expectation": "等待季度数据", "main_concern": "价格变化影响判断", "validation_question": "是否出现新的经营证据"}).json()
    return client.post(f"/api/memories/{item['id']}/confirm").json()


def test_review_task_is_idempotent_and_user_isolated():
    client, current, user_a, user_b, engine = _client()
    try:
        memory = _confirmed_memory(client)
        payload = {"source_memory_id": memory["id"], "task_type": "user_requested", "trigger_reason": "主动回看旧判断"}
        first = client.post("/api/memory-review/tasks", json=payload)
        second = client.post("/api/memory-review/tasks", json=payload)
        assert first.status_code == 201 and second.status_code == 201
        assert first.json()["id"] == second.json()["id"] and second.json()["reused"] is True
        current["id"] = user_b
        assert client.get("/api/memory-review/tasks").json()["items"] == []
        assert client.get(f"/api/memory-review/tasks/{first.json()['id']}").status_code == 404
        current["id"] = user_a
        assert client.get("/api/memory-review/tasks").json()["pagination"]["total"] == 1
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_task_completion_requires_user_confirmed_reflection_and_keeps_snapshot():
    client, _, _, _, engine = _client()
    try:
        memory = _confirmed_memory(client)
        task = client.post("/api/memory-review/tasks", json={"source_memory_id": memory["id"], "task_type": "user_requested", "trigger_reason": "回看"}).json()
        assert client.post(f"/api/memory-review/tasks/{task['id']}/start").json()["status"] == "in_progress"
        draft = client.post("/api/reflections/draft", json={"original_text": memory["original_text"], "symbol": "600000", "source_memory_id": memory["id"], "review_task_id": task["id"], "outcome_text": "价格发生变化，但没有新增基本面证据", "user_conclusion": "事实不足，暂不改变原判断"}).json()
        assert draft["status"] == "draft" and draft["market_snapshot"]["data_as_of"] is not None
        blocked = client.post(f"/api/memory-review/tasks/{task['id']}/complete", json={"reflection_id": draft["id"]})
        assert blocked.status_code == 409
        confirmed = client.post(f"/api/reflections/{draft['id']}/confirm").json()
        completed = client.post(f"/api/memory-review/tasks/{task['id']}/complete", json={"reflection_id": confirmed["id"]})
        assert completed.status_code == 200 and completed.json()["status"] == "completed"
        detail = client.get(f"/api/reflections/{draft['id']}").json()
        assert detail["market_snapshot"] == draft["market_snapshot"]
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_reflection_cannot_confirm_without_user_conclusion():
    client, _, _, _, engine = _client()
    try:
        draft = client.post("/api/reflections/draft", json={"original_text": "回看", "symbol": "600000"}).json()
        result = client.post(f"/api/reflections/{draft['id']}/confirm")
        assert result.status_code == 409 and "复盘结论" in result.json()["detail"]
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_pattern_draft_needs_owned_evidence_and_disable_removes_context():
    client, current, user_a, user_b, engine = _client()
    try:
        memory = _confirmed_memory(client)
        draft = client.post("/api/confirmed-patterns/drafts", json={"original_text": "价格变化时先检查事实是否变化", "evidence_memory_ids": [memory["id"]]})
        assert draft.status_code == 201 and draft.json()["status"] == "draft"
        pattern_id = draft.json()["id"]
        confirmed = client.post(f"/api/confirmed-patterns/{pattern_id}/confirm").json()
        assert confirmed["use_in_future_context"] is True
        disabled = client.post(f"/api/confirmed-patterns/{pattern_id}/disable").json()
        assert disabled["status"] == "disabled" and disabled["use_in_future_context"] is False
        current["id"] = user_b
        assert client.post("/api/confirmed-patterns/drafts", json={"original_text": "越权", "evidence_memory_ids": [memory["id"]]}).status_code == 400
        assert client.get("/api/confirmed-patterns").json()["items"] == []
        current["id"] = user_a
        assert client.post(f"/api/confirmed-patterns/{pattern_id}/enable").json()["status"] == "confirmed"
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_weekly_reflection_is_draft_then_fixed_confirmation():
    client, _, _, _, engine = _client()
    try:
        first = _confirmed_memory(client, "担心继续下跌")
        second = client.post("/api/memories/quick-draft", json={"original_text": "仍在等待财务验证", "symbol": "600000", "emotional_state": "担心继续下跌", "occurred_on": date.today().isoformat()}).json()
        client.post(f"/api/memories/{second['id']}/confirm")
        payload = {"period_start": (date.today() - timedelta(days=6)).isoformat(), "period_end": date.today().isoformat()}
        draft = client.post("/api/weekly-reflections/generate", json=payload)
        assert draft.status_code == 201 and draft.json()["status"] == "draft" and draft.json()["user_confirmed"] is False
        assert draft.json()["content"]["counts"]["new_memories"] == 2
        confirmed = client.post(f"/api/weekly-reflections/{draft.json()['id']}/confirm").json()
        assert confirmed["status"] == "confirmed" and confirmed["user_confirmed"] is True
        assert client.patch(f"/api/weekly-reflections/{draft.json()['id']}", json={"content": {"changed": True}}).status_code == 409
        assert client.post("/api/weekly-reflections/generate", json=payload).json()["status"] == "draft"
        assert first["original_text"] == "担心继续下跌"
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_overview_uses_completed_trade_day_and_real_counts():
    client, _, _, _, engine = _client()
    try:
        _confirmed_memory(client)
        overview = client.get("/api/memory-review/overview")
        assert overview.status_code == 200
        body = overview.json()
        assert body["counts"]["total_memories"] == 1
        assert body["data_as_of"] < date.today().isoformat()
        assert body["weekly_summary_preview"]["observation"] is None
    finally:
        app.dependency_overrides.clear(); engine.dispose()
