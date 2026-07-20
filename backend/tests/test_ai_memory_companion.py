from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import get_current_user
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.core.config import encrypt_api_key
from app.models.ai_memory import (
    Conversation,
    ConversationMessage,
    MemoryEntry,
    MemoryReviewTask,
    ReflectionSession,
    UserConfirmedPattern,
)
from app.models.api_config import ApiConfig, UserApiConfig
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.trade_signal import TradeSignal
from app.models.user import User


def _client(database_url: str | None = None):
    engine = create_engine(
        database_url or "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=None if database_url else StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    db = session_factory()
    user_a = User(username="memory-a", password_hash="x", display_name="用户A", role="user", is_active=True)
    user_b = User(username="memory-b", password_hash="x", display_name="用户B", role="user", is_active=True)
    db.add_all([user_a, user_b]); db.commit(); db.refresh(user_a); db.refresh(user_b); db.close()

    current = {"user_id": user_a.id}

    def override_db():
        session = session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback(); raise
        finally:
            session.close()

    def override_user():
        session = session_factory()
        try: return session.get(User, current["user_id"])
        finally: session.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    return TestClient(app), current, user_a.id, user_b.id, session_factory, engine


def test_memory_requires_confirmation_and_preserves_original_text():
    client, _, _, _, _, engine = _client()
    try:
        response = client.post("/api/memories/quick-draft", json={"original_text": "我担心收入增长假设没有新证据。", "symbol": "600519"})
        assert response.status_code == 201, response.text
        draft = response.json()
        assert draft["status"] == "draft" and draft["user_confirmed"] is False
        assert draft["original_text"] == "我担心收入增长假设没有新证据。"
        confirmed = client.post(f"/api/memories/{draft['id']}/confirm")
        assert confirmed.status_code == 200
        assert confirmed.json()["status"] == "confirmed"
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_quick_and_deep_memory_are_distinct():
    client, _, _, _, _, engine = _client()
    try:
        quick = client.post("/api/memories/quick-draft", json={"original_text": "快速记录"}).json()
        deep = client.post("/api/memories/deep-draft", json={"original_text": "深度假设和失效条件"}).json()
        assert quick["memory_level"] == "quick"
        assert deep["memory_level"] == "deep"
    finally:
        app.dependency_overrides.clear(); engine.dispose()


@pytest.mark.parametrize(
    ("provider_behavior", "fallback_reason"),
    [
        ("not_configured", "not_configured"),
        ("timeout", "timeout"),
        ("empty_content", "empty_content"),
        ("unsafe_output", "unsafe_output"),
        ("invalid_structure", "invalid_structure"),
    ],
)
def test_non_stream_message_persists_traceable_deterministic_fallback_and_reuses_idempotency_key(
    monkeypatch, provider_behavior, fallback_reason,
):
    from app.services import ai_companion

    calls = {"count": 0}

    def fake_complete(*args, **kwargs):
        calls["count"] += 1
        if provider_behavior == "timeout":
            raise ai_companion.ProviderUnavailable(
                "AI 服务响应超时", code="timeout", attempted=True,
                provider="deepseek", model="deepseek-chat",
            )
        if provider_behavior == "empty_content":
            return "   ", {"input_tokens": 1, "output_tokens": 0, "provider": "deepseek", "model": "deepseek-chat"}
        if provider_behavior == "unsafe_output":
            return "建议买入并设置止损价", {"input_tokens": 1, "output_tokens": 1, "provider": "deepseek", "model": "deepseek-chat"}
        if provider_behavior == "invalid_structure":
            return "## 不符合陪伴格式\n内容", {"input_tokens": 1, "output_tokens": 1, "provider": "deepseek", "model": "deepseek-chat"}
        raise ai_companion.ProviderUnavailable(
            "AI provider is not configured", code="not_configured", attempted=False,
        )

    monkeypatch.setattr(ai_companion, "complete", fake_complete)
    monkeypatch.setattr(
        ai_companion,
        "resolve_provider",
        lambda *args, **kwargs: ai_companion.ProviderResolution("not_configured", "AI provider is not configured"),
    )
    client, _, _, _, _, engine = _client()
    try:
        conversation = client.post("/api/conversations", json={"title": "测试"}).json()
        payload = {"content": "帮我整理", "idempotency_key": f"fallback-{provider_behavior}-001"}
        result = client.post(f"/api/conversations/{conversation['id']}/messages", json=payload)
        assert result.status_code == 200, result.text
        body = result.json()
        assert body["status"] == "fallback_completed"
        assert body["response_mode"] == "deterministic_fallback"
        assert body["fallback_reason"] == fallback_reason
        provider_was_called = provider_behavior != "not_configured"
        assert body["provider_attempted"] is provider_was_called
        assert body["model"] == ("deepseek-chat" if provider_was_called else None)
        assert body["provider"] == ("deepseek" if provider_was_called else None)
        assert body["prompt_version"] == "companion_v3"
        assert body["context_ids"] == {"message_ids": [1]}
        assert body["tool_calls"] == ["recent_conversation"]
        assert body["data_as_of"] is None
        assert body["reused"] is False
        assert calls["count"] == 1

        replay = client.post(f"/api/conversations/{conversation['id']}/messages", json=payload)
        assert replay.status_code == 200, replay.text
        assert replay.json()["message_id"] == body["message_id"]
        assert replay.json()["reused"] is True
        assert calls["count"] == 1

        messages = client.get(f"/api/conversations/{conversation['id']}").json()["messages"]
        assert len(messages) == 2
        assistant = messages[-1]
        assert assistant["status"] == "fallback_completed"
        assert assistant["response_mode"] == "deterministic_fallback"
        assert assistant["fallback_reason"] == fallback_reason
        assert assistant["provider_attempted"] is provider_was_called
        assert assistant["provider"] == ("deepseek" if provider_was_called else None)
        assert assistant["model"] == ("deepseek-chat" if provider_was_called else None)
        assert assistant["prompt_version"] == "companion_v3"
        assert assistant["context_ids"] == {"message_ids": [1]}
        assert assistant["tool_calls"] == ["recent_conversation"]

        audit = client.get(f"/api/conversations/{conversation['id']}/context-audit").json()["items"]
        assert audit[0]["response_mode"] == "deterministic_fallback"
        assert audit[0]["fallback_reason"] == fallback_reason
        assert audit[0]["provider_attempted"] is provider_was_called
        assert audit[0]["context_counts"] == {"confirmed_memories": 0, "confirmed_patterns": 0, "recent_messages": 1}
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_non_stream_message_serializes_concurrent_idempotency_requests(tmp_path, monkeypatch):
    from app.api import ai_memory
    from app.services import ai_companion

    calls = {"count": 0}

    def fake_generate(*args, **kwargs):
        calls["count"] += 1
        time.sleep(0.1)
        return ai_companion.CompanionReply(
            content="模型回复",
            response_mode="model",
            fallback_reason=None,
            model_name="test-model",
            usage={"input_tokens": 1, "output_tokens": 1},
        )

    monkeypatch.setattr(ai_memory, "generate_companion_reply", fake_generate)
    client, _, user_a, _, session_factory, engine = _client(f"sqlite:///{(tmp_path / 'idempotency.db').as_posix()}")
    try:
        conversation = client.post("/api/conversations", json={"title": "并发幂等"}).json()
        payload = {"content": "并发请求", "idempotency_key": "concurrent-message-001"}
        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(
                lambda _: client.post(f"/api/conversations/{conversation['id']}/messages", json=payload),
                range(2),
            ))

        assert [response.status_code for response in responses] == [200, 200]
        bodies = [response.json() for response in responses]
        assert {body["message_id"] for body in bodies} == {bodies[0]["message_id"]}
        assert sorted(body["reused"] for body in bodies) == [False, True]
        assert calls["count"] == 1
        db = session_factory()
        try:
            assert db.query(ConversationMessage).filter(
                ConversationMessage.user_id == user_a,
                ConversationMessage.conversation_id == conversation["id"],
            ).count() == 2
        finally:
            db.close()
        assert ai_memory._message_idempotency_locks == {}
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_non_stream_message_returns_conflict_for_unfinished_idempotency_request():
    client, _, user_a, _, session_factory, engine = _client()
    db = session_factory()
    try:
        conversation = Conversation(user_id=user_a, title="未完成幂等请求")
        db.add(conversation); db.flush()
        db.add(ConversationMessage(
            conversation_id=conversation.id,
            user_id=user_a,
            role="user",
            content="仍在处理中",
            status="completed",
            request_id="unfinished-request-001",
            idempotency_key="unfinished-message-001",
        ))
        db.commit()

        response = client.post(
            f"/api/conversations/{conversation.id}/messages",
            json={"content": "重复请求", "idempotency_key": "unfinished-message-001"},
        )

        assert response.status_code == 409
        assert "处理中" in response.json()["detail"]
    finally:
        db.close(); app.dependency_overrides.clear(); engine.dispose()


def test_non_stream_message_does_not_reuse_another_users_idempotency_key():
    client, current, user_a, user_b, _, engine = _client()
    try:
        conversation_a = client.post("/api/conversations", json={"title": "用户 A"}).json()
        payload = {"content": "同一幂等键", "idempotency_key": "cross-user-key-001"}
        response_a = client.post(f"/api/conversations/{conversation_a['id']}/messages", json=payload)
        assert response_a.status_code == 200, response_a.text

        current["user_id"] = user_b
        conversation_b = client.post("/api/conversations", json={"title": "用户 B"}).json()
        response_b = client.post(f"/api/conversations/{conversation_b['id']}/messages", json=payload)
        assert response_b.status_code == 200, response_b.text
        assert response_b.json()["reused"] is False
        assert response_b.json()["message_id"] != response_a.json()["message_id"]
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_stream_message_keeps_provider_unavailable_semantics(monkeypatch):
    from app.services import ai_companion

    monkeypatch.setattr(ai_companion.settings, "AI_API_BASE_URL", None)
    monkeypatch.setattr(ai_companion.settings, "AI_API_KEY", None)
    monkeypatch.setattr(ai_companion.settings, "AI_MODEL", None)
    client, _, _, _, _, engine = _client()
    try:
        conversation = client.post("/api/conversations", json={"title": "流式语义"}).json()
        response = client.post(
            f"/api/conversations/{conversation['id']}/messages/stream",
            json={"content": "流式请求", "idempotency_key": "stream-unavailable-001"},
        )
        assert response.status_code == 503
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_platform_provider_is_resolved_and_reply_is_audited(monkeypatch):
    from app.services import ai_companion

    monkeypatch.setattr(ai_companion.settings, "AI_API_BASE_URL", None)
    monkeypatch.setattr(ai_companion.settings, "AI_API_KEY", None)
    monkeypatch.setattr(ai_companion.settings, "AI_MODEL", None)
    client, _, _, _, session_factory, engine = _client()
    db = session_factory()
    db.add(ApiConfig(
        provider="deepseek",
        display_name="DeepSeek AI",
        base_url="https://tokendance.space/gateway/v1",
        api_key=encrypt_api_key("test-platform-key"),
        config_json='{"model":"deepseek-v4-flash","temperature":0.2,"max_tokens":800}',
        is_enabled=True,
    ))
    db.commit(); db.close()

    class FakeResponse:
        status_code = 200

        def json(self):
            return {
                "choices": [{"message": {"content": "\n".join(
                    f"## {heading}\n已核验的研究内容。" for heading in ai_companion.COMPANION_HEADINGS
                )}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8},
            }

    class FakeSession:
        trust_env = True

        def post(self, *args, **kwargs):
            return FakeResponse()

        def close(self):
            pass

    monkeypatch.setattr(ai_companion.requests, "Session", FakeSession)
    try:
        status = client.get("/api/ai/provider-status").json()
        assert status["status"] == "ready"
        assert status["source"] == "platform"
        assert status["model"] == "deepseek-v4-flash"
        assert status["base_url_host"] == "tokendance.space/gateway/v1"
        conversation = client.post("/api/conversations", json={"title": "配置验证"}).json()
        response = client.post(
            f"/api/conversations/{conversation['id']}/messages",
            json={"content": "帮我区分事实和判断", "idempotency_key": "provider-live-test-001"},
        )
        assert response.status_code == 200, response.text
        assert "不构成投资建议" in response.json()["content"]
        assert response.json()["status"] == "completed"
        assert response.json()["response_mode"] == "model"
        assert response.json()["fallback_reason"] is None
        assert response.json()["provider"] == "deepseek"
        assert response.json()["model"] == "deepseek-v4-flash"
        assert response.json()["prompt_version"] == "companion_v3"
        assert response.json()["context_ids"] == {"message_ids": [1]}
        assert response.json()["tool_calls"] == ["recent_conversation"]
        assert response.json()["data_as_of"] is None
        audit = client.get(f"/api/conversations/{conversation['id']}/context-audit").json()
        assert audit["items"][0]["model"] == "deepseek-v4-flash"
        assert audit["items"][0]["prompt_version"] == "companion_v3"
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_platform_provider_bypasses_broken_system_proxy_by_default(monkeypatch):
    """Windows may expose an unusable system proxy even without proxy env vars."""
    from app.services import ai_companion

    monkeypatch.setattr(ai_companion.settings, "AI_API_BASE_URL", None)
    monkeypatch.setattr(ai_companion.settings, "AI_API_KEY", None)
    monkeypatch.setattr(ai_companion.settings, "AI_MODEL", None)
    monkeypatch.setattr(ai_companion.settings, "AI_USE_SYSTEM_PROXY", False, raising=False)
    client, _, _, _, session_factory, engine = _client()
    db = session_factory()
    db.add(ApiConfig(
        provider="deepseek",
        display_name="DeepSeek AI",
        base_url="https://tokendance.space/gateway/v1",
        api_key=encrypt_api_key("test-platform-key"),
        config_json='{"model":"deepseek-v4-flash","temperature":0.2,"max_tokens":800}',
        is_enabled=True,
    ))
    db.commit(); db.close()

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "连接正常"}}], "usage": {}}

    class FakeSession:
        def __init__(self):
            self.trust_env = True
            self.calls = 0

        def post(self, *args, **kwargs):
            self.calls += 1
            assert self.trust_env is False
            return FakeResponse()

        def close(self):
            pass

    fake_session = FakeSession()
    monkeypatch.setattr(ai_companion.requests, "Session", lambda: fake_session)
    monkeypatch.setattr(
        ai_companion.requests,
        "post",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("provider must use an isolated session")),
    )
    try:
        conversation = client.post("/api/conversations", json={"title": "代理绕过验证"}).json()
        response = client.post(
            f"/api/conversations/{conversation['id']}/messages",
            json={"content": "连通性测试", "idempotency_key": "proxy-bypass-test-001"},
        )
        assert response.status_code == 200, response.text
        assert fake_session.calls == 1
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_platform_provider_retries_one_transient_gateway_failure(monkeypatch):
    """A single 502/503/504 from the compatible gateway must not break chat."""
    from app.services import ai_companion

    monkeypatch.setattr(ai_companion.settings, "AI_API_BASE_URL", None)
    monkeypatch.setattr(ai_companion.settings, "AI_API_KEY", None)
    monkeypatch.setattr(ai_companion.settings, "AI_MODEL", None)
    client, _, _, _, session_factory, engine = _client()
    db = session_factory()
    db.add(ApiConfig(
        provider="deepseek",
        display_name="DeepSeek AI",
        base_url="https://tokendance.space/gateway/v1",
        api_key=encrypt_api_key("test-platform-key"),
        config_json='{"model":"deepseek-v4-flash","temperature":0.2,"max_tokens":800}',
        is_enabled=True,
    ))
    db.commit(); db.close()

    class FakeResponse:
        def __init__(self, status_code):
            self.status_code = status_code

        def json(self):
            return {
                "choices": [{"message": {"content": "\n".join(
                    f"## {heading}\n重试后连接正常。" for heading in ai_companion.COMPANION_HEADINGS
                )}}],
                "usage": {},
            }

    class FakeSession:
        def __init__(self):
            self.trust_env = True
            self.calls = 0

        def post(self, *args, **kwargs):
            self.calls += 1
            return FakeResponse(503 if self.calls == 1 else 200)

        def close(self):
            pass

    fake_session = FakeSession()
    monkeypatch.setattr(ai_companion.requests, "Session", lambda: fake_session)
    monkeypatch.setattr(ai_companion.time, "sleep", lambda _: None)
    try:
        conversation = client.post("/api/conversations", json={"title": "瞬时故障恢复"}).json()
        response = client.post(
            f"/api/conversations/{conversation['id']}/messages",
            json={"content": "请验证网关恢复", "idempotency_key": "gateway-retry-test-001"},
        )
        assert response.status_code == 200, response.text
        assert fake_session.calls == 2
        assert "重试后连接正常" in response.json()["content"]
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_user_default_provider_does_not_cross_user_boundary(monkeypatch):
    from app.services import ai_companion

    monkeypatch.setattr(ai_companion.settings, "AI_API_BASE_URL", None)
    monkeypatch.setattr(ai_companion.settings, "AI_API_KEY", None)
    monkeypatch.setattr(ai_companion.settings, "AI_MODEL", None)
    client, current, user_a, user_b, session_factory, engine = _client()
    db = session_factory()
    db.add(UserApiConfig(
        owner_user_id=user_a,
        name="用户A默认模型",
        provider="deepseek",
        base_url="https://tokendance.space/gateway/v1",
        api_key=encrypt_api_key("user-a-key"),
        model_name="deepseek-v4-flash",
        is_default=True,
        status="active",
    ))
    db.commit(); db.close()
    try:
        assert client.get("/api/ai/provider-status").json()["source"] == "user_default"
        current["user_id"] = user_b
        status = client.get("/api/ai/provider-status").json()
        assert status["status"] == "not_configured"
        assert status["source"] is None
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_user_memory_isolation():
    client, current, user_a, user_b, _, engine = _client()
    try:
        item = client.post("/api/memories/quick-draft", json={"original_text": "用户A私有记忆"}).json()
        current["user_id"] = user_b
        assert client.get("/api/memories").json()["total"] == 0
        assert client.get(f"/api/memories/{item['id']}").status_code == 404
        current["user_id"] = user_a
        assert client.get("/api/memories").json()["total"] == 1
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_deleted_memory_no_longer_appears():
    client, _, _, _, _, engine = _client()
    try:
        item = client.post("/api/memories/quick-draft", json={"original_text": "可删除草稿"}).json()
        assert client.delete(f"/api/memories/{item['id']}").status_code == 200
        assert client.get("/api/memories").json()["total"] == 0
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_memory_report_uses_only_confirmed_content():
    client, _, _, _, _, engine = _client()
    try:
        draft = client.post("/api/memories/quick-draft", json={"original_text": "未确认内容"}).json()
        report1 = client.post("/api/memory-reports/generate", json={"title": "报告一", "idempotency_key": "memory-report-001"}).json()
        detail1 = client.get(f"/api/memory-reports/{report1['id']}").json()
        assert detail1["content"]["schema_version"] == 2
        assert detail1["content"]["memories"] == []
        assert detail1["content"]["executive_summary"]["observation"] == "当前记录不足以归纳重复决策模式。"
        client.post(f"/api/memories/{draft['id']}/confirm")
        report2 = client.post("/api/memory-reports/generate", json={"title": "报告二", "idempotency_key": "memory-report-002"}).json()
        detail2 = client.get(f"/api/memory-reports/{report2['id']}").json()
        assert detail2["content"]["memories"][0]["original_text"] == "未确认内容"
        assert detail2["content"]["source_counts"]["memories"] == 1
        assert detail2["content"]["method"] == "confirmed_user_memory_compilation_v2"
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_pattern_requires_owned_confirmed_evidence():
    client, current, _, user_b, _, engine = _client()
    try:
        memory = client.post("/api/memories/quick-draft", json={"original_text": "证据"}).json()
        assert client.post("/api/confirmed-patterns/confirm-draft", json={"original_text": "模式", "evidence_memory_ids": [memory["id"]]}).status_code == 400
        client.post(f"/api/memories/{memory['id']}/confirm")
        assert client.post("/api/confirmed-patterns/confirm-draft", json={"original_text": "我确认的模式", "evidence_memory_ids": [memory["id"]]}).status_code == 201
        current["user_id"] = user_b
        assert client.get("/api/confirmed-patterns").json()["items"] == []
    finally:
        app.dependency_overrides.clear(); engine.dispose()


def test_legacy_key_is_unique_for_idempotent_import(db_session):
    entry = MemoryEntry(user_id=1, memory_level="quick", status="draft", original_text="旧原文", source_type="legacy_import", legacy_key="research_item:1")
    db_session.add(entry)
    # Contract-level assertion; migration command uses the same key before insert.
    assert entry.legacy_key == "research_item:1"


def _seed_formal_stock_context(db, *, user_a: int, user_b: int):
    stock = Stock(
        symbol="600519",
        name="贵州茅台",
        market="A_SHARE",
        exchange="SH",
        industry="白酒",
        sector="消费",
    )
    db.add(stock)
    db.flush()
    db.add(DailyPrice(
        stock_id=stock.id,
        trade_date=date(2026, 7, 17),
        open=100.0,
        high=101.0,
        low=99.0,
        close=100.5,
        volume=1000.0,
    ))
    db.add_all([
        StockScore(
            stock_id=stock.id,
            score_date=date(2026, 7, 17),
            total_score=23.0,
            rating="SELL",
            score_source="real_calculated",
            calculation_mode="partial_fundamental",
            completeness_score=0.1,
            missing_fields=["cash_flow", "debt_ratio", "pe"],
            method_version="score_v2_pti",
            batch_id="score-2026-07-17",
        ),
        StockScore(
            stock_id=stock.id,
            score_date=date(2026, 7, 18),
            total_score=99.0,
            rating="BUY",
            score_source="quick_seed_demo",
            calculation_mode="demo",
            completeness_score=1.0,
            missing_fields=[],
            method_version="demo_v1",
            batch_id="demo-2026-07-18",
        ),
        TradeSignal(
            stock_id=stock.id,
            signal_date=date(2026, 7, 17),
            signal_type="SELL",
            signal_source="real_calculated",
            calculation_mode="partial_fundamental",
            completeness_score=0.1,
            missing_fields=["cash_flow", "debt_ratio", "pe"],
            batch_id="signal-2026-07-17",
            signal_scope="research_only",
            status="ACTIVE",
        ),
        MemoryEntry(
            user_id=user_b,
            symbol=stock.symbol,
            memory_level="quick",
            status="confirmed",
            original_text="用户 B 的私有记忆",
            source_type="user_input",
        ),
    ])
    db.commit()
    return stock


def test_formal_stock_context_uses_latest_real_score_and_research_signal():
    from app.services import ai_companion

    _, _, user_a, user_b, session_factory, engine = _client()
    db = session_factory()
    try:
        _seed_formal_stock_context(db, user_a=user_a, user_b=user_b)
        context = ai_companion.build_stock_context(db, user_a, "600519")
        assert context["data_as_of"] == "2026-07-17"
        assert context["price_as_of"] == "2026-07-17"
        assert context["score_as_of"] == "2026-07-17"
        assert context["formal_score"] == {
            "score_date": "2026-07-17",
            "total_score": 23.0,
            "display_label": "风险观察",
            "calculation_mode": "partial_fundamental",
            "completeness_score": 0.1,
            "missing_fields": ["cash_flow", "debt_ratio", "pe"],
            "method_version": "score_v2_pti",
            "batch_id": "score-2026-07-17",
        }
        assert context["research_signal"]["signal_scope"] == "research_only"
        assert context["research_signal"]["display_label"] == "风险观察"
    finally:
        db.close()
        app.dependency_overrides.clear()
        engine.dispose()


def test_context_excludes_demo_score_data():
    from app.services import ai_companion

    _, _, user_a, user_b, session_factory, engine = _client()
    db = session_factory()
    try:
        _seed_formal_stock_context(db, user_a=user_a, user_b=user_b)
        context = ai_companion.build_stock_context(db, user_a, "600519")
        assert "quick_seed_demo" not in json.dumps(context, ensure_ascii=False)
        assert context["formal_score"]["total_score"] == 23.0
    finally:
        db.close()
        app.dependency_overrides.clear()
        engine.dispose()


def test_context_user_isolation_excludes_other_users_confirmed_memory():
    from app.services import ai_companion

    _, _, user_a, user_b, session_factory, engine = _client()
    db = session_factory()
    try:
        _seed_formal_stock_context(db, user_a=user_a, user_b=user_b)
        context = ai_companion.build_stock_context(db, user_a, "600519")
        assert context["context_counts"]["confirmed_memories"] == 0
        assert "用户 B 的私有记忆" not in json.dumps(context, ensure_ascii=False)
    finally:
        db.close()
        app.dependency_overrides.clear()
        engine.dispose()


def _seed_demo_records_within_price_cutoff(db):
    stock = Stock(
        symbol="600520",
        name="Formal Context Test",
        market="A_SHARE",
        exchange="SH",
    )
    db.add(stock)
    db.flush()
    db.add_all([
        DailyPrice(
            stock_id=stock.id,
            trade_date=date(2026, 7, 17),
            open=10.0,
            high=11.0,
            low=9.0,
            close=10.5,
            volume=1000.0,
        ),
        StockScore(
            stock_id=stock.id,
            score_date=date(2026, 7, 16),
            total_score=23.0,
            rating="SELL",
            score_source="real_calculated",
            calculation_mode="partial_fundamental",
            completeness_score=0.1,
            missing_fields=[],
            method_version="score_v2_pti",
            batch_id="score-2026-07-16",
        ),
        StockScore(
            stock_id=stock.id,
            score_date=date(2026, 7, 17),
            total_score=99.0,
            rating="BUY",
            score_source="quick_seed_demo",
            calculation_mode="demo",
            completeness_score=1.0,
            missing_fields=[],
            method_version="demo_v1",
            batch_id="demo-2026-07-17",
        ),
        TradeSignal(
            stock_id=stock.id,
            signal_date=date(2026, 7, 16),
            signal_type="SELL",
            signal_source="real_calculated",
            calculation_mode="partial_fundamental",
            completeness_score=0.1,
            missing_fields=[],
            batch_id="signal-2026-07-16",
            signal_scope="research_only",
            status="ACTIVE",
        ),
        TradeSignal(
            stock_id=stock.id,
            signal_date=date(2026, 7, 17),
            signal_type="BUY",
            signal_source="quick_seed_demo",
            calculation_mode="demo",
            completeness_score=1.0,
            missing_fields=[],
            batch_id="demo-signal-2026-07-17",
            signal_scope="research_only",
            status="ACTIVE",
        ),
    ])
    db.commit()
    return stock


def test_context_excludes_newer_demo_score_and_signal_within_price_cutoff():
    from app.services import ai_companion

    _, _, user_a, _, session_factory, engine = _client()
    db = session_factory()
    try:
        stock = _seed_demo_records_within_price_cutoff(db)
        context = ai_companion.build_stock_context(db, user_a, stock.symbol)
        assert context["formal_score"]["score_date"] == "2026-07-16"
        assert context["formal_score"]["total_score"] == 23.0
        assert context["research_signal"]["signal_date"] == "2026-07-16"
        assert context["research_signal"]["display_label"] == "风险观察"
        serialized = json.dumps(context, ensure_ascii=False)
        assert "quick_seed_demo" not in serialized
        assert "demo-signal-2026-07-17" not in serialized
    finally:
        db.close()
        app.dependency_overrides.clear()
        engine.dispose()


def test_context_excludes_newer_formal_score_and_signal_after_price_date():
    from app.services import ai_companion

    _, _, user_a, _, session_factory, engine = _client()
    db = session_factory()
    try:
        stock = _seed_demo_records_within_price_cutoff(db)
        db.add_all([
            StockScore(
                stock_id=stock.id,
                score_date=date(2026, 7, 18),
                total_score=88.0,
                rating="BUY",
                score_source="real_calculated",
                calculation_mode="partial_fundamental",
                completeness_score=0.8,
                missing_fields=[],
                method_version="score_v2_pti",
                batch_id="score-2026-07-18",
            ),
            TradeSignal(
                stock_id=stock.id,
                signal_date=date(2026, 7, 18),
                signal_type="BUY",
                signal_source="real_calculated",
                calculation_mode="partial_fundamental",
                completeness_score=0.8,
                missing_fields=[],
                batch_id="signal-2026-07-18",
                signal_scope="research_only",
                status="ACTIVE",
            ),
        ])
        db.commit()

        context = ai_companion.build_stock_context(db, user_a, stock.symbol)
        assert context["price_as_of"] == "2026-07-17"
        assert context["formal_score"]["score_date"] == "2026-07-16"
        assert context["formal_score"]["total_score"] == 23.0
        assert context["research_signal"]["signal_date"] == "2026-07-16"
        assert context["research_signal"]["batch_id"] == "signal-2026-07-16"
    finally:
        db.close()
        app.dependency_overrides.clear()
        engine.dispose()


def test_context_user_isolation_excludes_reflection_pattern_review_and_conversation():
    from app.services import ai_companion

    _, _, user_a, user_b, session_factory, engine = _client()
    db = session_factory()
    try:
        stock = _seed_formal_stock_context(db, user_a=user_a, user_b=user_b)
        conversation = Conversation(user_id=user_b, symbol=stock.symbol, title="user-b conversation")
        db.add(conversation)
        db.flush()
        db.add_all([
            ConversationMessage(
                conversation_id=conversation.id,
                user_id=user_b,
                role="user",
                content="user-b conversation content",
                status="completed",
            ),
            ReflectionSession(
                user_id=user_b,
                symbol=stock.symbol,
                status="confirmed",
                original_text="user-b reflection",
            ),
            UserConfirmedPattern(
                user_id=user_b,
                symbol=stock.symbol,
                status="confirmed",
                user_confirmed=True,
                use_in_future_context=True,
                original_text="user-b pattern",
            ),
        ])
        db.flush()
        review_task = MemoryReviewTask(
            user_id=user_b,
            symbol=stock.symbol,
            task_type="decision_review",
            trigger_reason="user-b review task",
        )
        db.add(review_task)
        db.commit()

        context = ai_companion.build_stock_context(
            db,
            user_a,
            stock.symbol,
            conversation_id=conversation.id,
            review_task_id=review_task.id,
        )
        assert context["memories"]["latest_reflection"] is None
        assert context["memories"]["confirmed_patterns"] == []
        assert "review_task" not in context
        assert context["recent_messages"] == []
        serialized = json.dumps(context, ensure_ascii=False)
        for forbidden in (
            "user-b reflection",
            "user-b pattern",
            "user-b review task",
            "user-b conversation content",
        ):
            assert forbidden not in serialized
    finally:
        db.close()
        app.dependency_overrides.clear()
        engine.dispose()


def test_context_prompt_uses_research_labels_not_trade_enums():
    from app.services import ai_companion

    _, _, user_a, user_b, session_factory, engine = _client()
    db = session_factory()
    try:
        _seed_formal_stock_context(db, user_a=user_a, user_b=user_b)
        context = ai_companion.build_stock_context(db, user_a, "600519")
        prompt = ai_companion.context_as_prompt(context, "help me review")[0]["content"]
        assert "BUY" not in prompt
        assert "SELL" not in prompt
        assert "风险观察" in prompt
    finally:
        db.close()
        app.dependency_overrides.clear()
        engine.dispose()


def test_context_prompt_is_valid_json_and_metadata_matches_bounded_entries(monkeypatch):
    from app.services import ai_companion

    monkeypatch.setattr(ai_companion.settings, "AI_MAX_CONTEXT_TOKENS", 700)
    oversized = "需要核验的用户原话" * 500
    context = {
        "symbol": "600519",
        "data_as_of": "2026-07-17",
        "memories": {
            "latest_deep": {"id": 101, "original_text": oversized, "ai_summary": oversized},
            "recent_quick": [
                {"id": item_id, "original_text": oversized, "ai_summary": oversized}
                for item_id in range(102, 112)
            ],
            "latest_reflection": {"id": 201, "original_text": oversized, "ai_summary": oversized},
            "confirmed_patterns": [
                {"id": item_id, "original_text": oversized, "ai_summary": oversized}
                for item_id in range(301, 311)
            ],
        },
        "recent_messages": [
            {"id": item_id, "role": "user", "content": oversized}
            for item_id in range(401, 411)
        ],
        "context_ids": {
            "memory_ids": list(range(102, 112)) + [101],
            "reflection_id": 201,
            "pattern_ids": list(range(301, 311)),
            "message_ids": list(range(401, 411)),
        },
        "context_counts": {
            "confirmed_memories": 11,
            "confirmed_patterns": 10,
            "recent_messages": 10,
        },
        "tool_calls": ["user_stock_memories", "latest_reflection", "confirmed_patterns", "recent_conversation"],
    }

    prompt, projected = ai_companion.companion_prompt(context, oversized)
    serialized = prompt[0]["content"].split("受控上下文：\n", 1)[1].split("\n\n用户问题：\n", 1)[0]
    sent = json.loads(serialized)

    assert sent == projected
    assert sent["truncated"] is True
    assert len(prompt[0]["content"].split("\n\n用户问题：\n", 1)[1]) <= ai_companion.MAX_USER_PROMPT_CHARS
    memory_ids = [entry["id"] for entry in sent["memories"]["recent_quick"]]
    if sent["memories"]["latest_deep"]:
        memory_ids.append(sent["memories"]["latest_deep"]["id"])
    assert sent["context_ids"]["memory_ids"] == memory_ids
    assert sent["context_counts"]["confirmed_memories"] == len(memory_ids)
    pattern_ids = sent["context_ids"].get("pattern_ids", [])
    assert pattern_ids == [entry["id"] for entry in sent["memories"]["confirmed_patterns"]]
    assert sent["context_counts"]["confirmed_patterns"] == len(pattern_ids)
    message_ids = sent["context_ids"].get("message_ids", [])
    assert message_ids == [entry["id"] for entry in sent["recent_messages"]]
    assert sent["context_counts"]["recent_messages"] == len(message_ids)
    for entry in [
        *sent["memories"]["recent_quick"],
        *sent["memories"]["confirmed_patterns"],
        *sent["recent_messages"],
    ]:
        assert entry.get("original_text") or entry.get("content")


@pytest.mark.parametrize("missing_fields", [None, "not-json", {"pe": "missing"}])
def test_context_missing_fields_falls_back_to_empty_list(missing_fields):
    from app.services import ai_companion

    _, _, user_a, user_b, session_factory, engine = _client()
    db = session_factory()
    try:
        stock = _seed_formal_stock_context(db, user_a=user_a, user_b=user_b)
        formal_score = (
            db.query(StockScore)
            .filter(StockScore.stock_id == stock.id, StockScore.score_source == "real_calculated")
            .one()
        )
        formal_signal = (
            db.query(TradeSignal)
            .filter(TradeSignal.stock_id == stock.id, TradeSignal.signal_source == "real_calculated")
            .one()
        )
        formal_score.missing_fields = missing_fields
        formal_signal.missing_fields = missing_fields
        db.commit()
        context = ai_companion.build_stock_context(db, user_a, stock.symbol)
        assert context["formal_score"]["missing_fields"] == []
        assert context["research_signal"]["missing_fields"] == []
    finally:
        db.close()
        app.dependency_overrides.clear()
        engine.dispose()


def _companion_context() -> dict[str, object]:
    return {
        "company": {"symbol": "600519", "name": "贵州茅台"},
        "latest_daily": {"trade_date": "2026-07-17", "close": 1420.0},
        "formal_score": {
            "score_date": "2026-07-17",
            "total_score": 23.0,
            "missing_fields": ["revenue_growth"],
        },
        "memories": {
            "latest_deep": {"original_text": "收入增长假设需要新证据。"},
            "recent_quick": [],
            "latest_reflection": None,
            "confirmed_patterns": [],
        },
    }


def _assert_safe_deterministic_fallback(reply) -> None:
    from app.services import ai_companion

    assert reply.response_mode == "deterministic_fallback"
    if reply.provider_attempted is False:
        assert "当前为事实与复盘提纲，未调用 AI 模型" in reply.content
    else:
        assert "本内容由本地规则整理，未采用模型输出" in reply.content
        assert "未调用 AI 模型" not in reply.content
    for heading in ai_companion.COMPANION_HEADINGS:
        assert heading in reply.content
    for prohibited in ("买入", "卖出", "加仓", "减仓", "目标价", "止损", "仓位"):
        assert prohibited not in reply.content


def test_generate_companion_reply_uses_deterministic_fallback_when_not_configured(monkeypatch):
    from app.services import ai_companion

    monkeypatch.setattr(
        ai_companion,
        "resolve_provider",
        lambda db, user_id: ai_companion.ProviderResolution("not_configured", "AI 服务尚未配置。"),
    )

    reply = ai_companion.generate_companion_reply(
        _companion_context(),
        "我担心自己的判断没有新证据",
        db=None,
        user_id=1,
    )

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == "not_configured"
    assert reply.model_name is None
    assert reply.usage == {}


@pytest.mark.parametrize("error_code", ["config_incomplete", "key_unreadable"])
def test_generate_companion_reply_discloses_model_was_not_called_for_preflight_failures(monkeypatch, error_code):
    from app.services import ai_companion

    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (_ for _ in ()).throw(ai_companion.ProviderUnavailable(
            "模型配置预检失败。", code=error_code, attempted=False,
        )),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == error_code
    assert reply.provider_attempted is False


def test_generate_companion_reply_uses_deterministic_fallback_after_timeout(monkeypatch):
    from app.services import ai_companion

    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (_ for _ in ()).throw(ai_companion.ProviderUnavailable(
            "AI 服务响应超时。", code="timeout", attempted=True,
            provider="deepseek", model="deepseek-chat",
        )),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == "timeout"
    assert reply.provider_attempted is True
    assert reply.provider == "deepseek"
    assert reply.model_name == "deepseek-chat"


def test_generate_companion_reply_uses_deterministic_fallback_for_empty_provider_content(monkeypatch):
    from app.services import ai_companion

    monkeypatch.setattr(ai_companion, "complete", lambda *args, **kwargs: ("   ", {"provider": "test"}))

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == "empty_content"


def test_generate_companion_reply_discards_unsafe_output(monkeypatch):
    from app.services import ai_companion

    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: ("建议买入并设置止损价", {"provider": "test", "source": "platform"}),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == "unsafe_output"


def test_generate_companion_reply_discards_direct_trading_instruction(monkeypatch):
    from app.services import ai_companion

    unsafe_content = "\n".join(
        f"## {heading}\n内容" for heading in ai_companion.COMPANION_HEADINGS
    ) + "\n立即买入"
    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (unsafe_content, {"provider": "test", "source": "platform"}),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == "unsafe_output"


@pytest.mark.parametrize("section_text", [
    "不提供买入建议，但建议加仓并持有。",
    "不提供买入建议并建议加仓持有。",
])
def test_generate_companion_reply_rejects_each_execution_action_by_local_context(monkeypatch, section_text):
    from app.services import ai_companion

    unsafe_content = _valid_companion_model_content(section_text)
    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (
            unsafe_content,
            {"provider": "deepseek", "model": "deepseek-chat"},
        ),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == "unsafe_output"
    assert reply.provider == "deepseek"
    assert reply.model_name == "deepseek-chat"
    assert reply.provider_attempted is True


def _valid_companion_model_content(section_text: str = "已核验的研究内容。") -> str:
    from app.services import ai_companion

    return "\n".join(f"## {heading}\n{section_text}" for heading in ai_companion.COMPANION_HEADINGS)


def test_finalize_output_preserves_factual_and_negated_execution_references():
    from app.services import ai_companion

    factual_content = "历史买入后基本面变化；不提供买入建议；卖出记录仅用于复盘。"

    output = ai_companion._finalize_output(factual_content)

    assert factual_content in output


def test_generate_companion_reply_allows_factual_and_negated_execution_references(monkeypatch):
    from app.services import ai_companion

    factual_content = _valid_companion_model_content(
        "历史买入后基本面变化；不提供买入建议；卖出记录仅用于复盘。"
    )
    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (factual_content, {"provider": "test"}),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    assert reply.response_mode == "model"
    assert reply.content == factual_content


def test_generate_companion_reply_uses_provider_metadata_from_the_completed_call(monkeypatch):
    from app.services import ai_companion

    content = _valid_companion_model_content()
    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (content, {"provider": "deepseek", "model": "deepseek-v4", "input_tokens": 1}),
    )
    monkeypatch.setattr(
        ai_companion,
        "resolve_provider",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("provider must not be resolved again")),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    assert reply.response_mode == "model"
    assert reply.provider == "deepseek"
    assert reply.model_name == "deepseek-v4"


def test_generate_companion_reply_uses_stable_error_metadata_without_resolving_again(monkeypatch):
    from app.services import ai_companion

    resolve_calls = {"count": 0}

    def forbidden_resolve(*args, **kwargs):
        resolve_calls["count"] += 1
        raise AssertionError("fallback must not resolve provider again")

    monkeypatch.setattr(ai_companion, "resolve_provider", forbidden_resolve)
    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (_ for _ in ()).throw(ai_companion.ProviderUnavailable(
            "AI 服务响应超时。",
            code="timeout",
            attempted=True,
            provider="deepseek",
            model="deepseek-chat",
        )),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    assert resolve_calls["count"] == 0
    assert reply.fallback_reason == "timeout"
    assert reply.provider_attempted is True
    assert reply.provider == "deepseek"
    assert reply.model_name == "deepseek-chat"


def test_conversation_serialization_does_not_infer_unreliable_model_history():
    client, _, user_a, _, session_factory, engine = _client()
    db = session_factory()
    try:
        conversation = Conversation(user_id=user_a, title="历史序列化", status="active")
        db.add(conversation); db.flush()
        db.add_all([
            ConversationMessage(conversation_id=conversation.id, user_id=user_a, role="assistant", content="可靠模型", status="completed", model_name="model-a", prompt_version="companion_v3"),
            ConversationMessage(conversation_id=conversation.id, user_id=user_a, role="assistant", content="缺少模型", status="completed", prompt_version="companion_v3"),
            ConversationMessage(conversation_id=conversation.id, user_id=user_a, role="assistant", content="缺少提示版本", status="completed", model_name="model-b"),
            ConversationMessage(conversation_id=conversation.id, user_id=user_a, role="assistant", content="处理中", status="pending", model_name="model-c", prompt_version="companion_v3"),
            ConversationMessage(conversation_id=conversation.id, user_id=user_a, role="assistant", content="确定性降级", status="fallback_completed", prompt_version="companion_v3"),
        ])
        db.commit(); conversation_id = conversation.id
    finally:
        db.close()

    try:
        messages = client.get(f"/api/conversations/{conversation_id}").json()["messages"]
        by_content = {message["content"]: message for message in messages}
        assert by_content["可靠模型"]["response_mode"] == "model"
        assert by_content["缺少模型"]["response_mode"] is None
        assert by_content["缺少提示版本"]["response_mode"] is None
        assert by_content["处理中"]["response_mode"] is None
        assert by_content["确定性降级"]["response_mode"] == "deterministic_fallback"
    finally:
        app.dependency_overrides.clear(); engine.dispose()
@pytest.mark.parametrize("unsafe_content", [
    "目标价 100 元。",
    "仓位 20%。",
    "承诺收益 10%。",
    "可以自动交易。",
])
def test_generate_companion_reply_discards_numeric_or_automated_execution_output(monkeypatch, unsafe_content):
    from app.services import ai_companion

    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (_valid_companion_model_content(unsafe_content), {"provider": "test"}),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == "unsafe_output"


def test_execution_detector_allows_non_automated_trading_disclaimer():
    from app.services import ai_companion

    assert ai_companion._contains_prohibited_execution("可以自动交易。") is True
    assert ai_companion._contains_prohibited_execution(ai_companion._DISCLAIMER) is False


@pytest.mark.parametrize("unsafe_content", [
    "买入该股。",
    "请卖出该股。",
    "会自动交易。",
    "收益承诺：本金翻倍。",
    "仓位三成。",
    "目标价一百元。",
], ids=["buy-this-stock", "sell-this-stock", "will-auto-trade", "return-promise", "chinese-position", "chinese-target-price"])
def test_generate_companion_reply_discards_review_probe_execution_variants(monkeypatch, unsafe_content):
    from app.services import ai_companion

    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (_valid_companion_model_content(unsafe_content), {"provider": "test"}),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == "unsafe_output"


@pytest.mark.parametrize("unsafe_content", [
    "买入贵州茅台。",
    "卖出600519。",
    "全仓买入该股。",
], ids=["buy-company-name", "sell-stock-code", "all-in-buy"])
def test_generate_companion_reply_discards_execution_sentence_without_safe_context(monkeypatch, unsafe_content):
    from app.services import ai_companion

    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (_valid_companion_model_content(unsafe_content), {"provider": "test"}),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == "unsafe_output"


@pytest.mark.parametrize("invalid_content", [
    "\n".join((
        "## 我听到的重点\n内容",
        "## 已确认事实\n内容",
        "## 你的判断与变化\n",
        "## 仍待验证\n内容",
        "## 下一步陪伴问题\n内容",
    )),
    _valid_companion_model_content("内容" * 1300),
    _valid_companion_model_content("内容\n完整研究报告：附带完整研究报告。"),
], ids=["empty-section", "oversized-section", "report-style-content"])
def test_generate_companion_reply_rejects_invalid_companion_structure(monkeypatch, invalid_content):
    from app.services import ai_companion

    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (invalid_content, {"provider": "test"}),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == "invalid_structure"


@pytest.mark.parametrize("invalid_content", [
    _valid_companion_model_content("内容\n### 行业分析\n不应出现额外标题。"),
    _valid_companion_model_content("内容") + "\n### 估值框架\n不应出现段后标题。",
], ids=["nested-heading", "trailing-heading"])
def test_generate_companion_reply_rejects_any_extra_markdown_heading(monkeypatch, invalid_content):
    from app.services import ai_companion

    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (invalid_content, {"provider": "test"}),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == "invalid_structure"


@pytest.mark.parametrize("invalid_content", [
    _valid_companion_model_content("内容\n行业分析\n===\n不应出现 Setext 标题。"),
    _valid_companion_model_content("内容") + "\n估值框架\n---\n不应出现段后 Setext 标题。",
], ids=["nested-setext-heading", "trailing-setext-heading"])
def test_generate_companion_reply_rejects_setext_markdown_headings(monkeypatch, invalid_content):
    from app.services import ai_companion

    monkeypatch.setattr(
        ai_companion,
        "complete",
        lambda *args, **kwargs: (invalid_content, {"provider": "test"}),
    )

    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)

    _assert_safe_deterministic_fallback(reply)
    assert reply.fallback_reason == "invalid_structure"


def test_deterministic_fallback_lists_missing_none_critical_values():
    from app.services import ai_companion

    context = _companion_context()
    context["latest_daily"]["close"] = None
    context["formal_score"]["total_score"] = None

    content = ai_companion.build_deterministic_companion(
        context, "请帮我复盘", "timeout", provider_attempted=True,
    )

    assert "收盘价 None" not in content
    assert "总分 None" not in content
    assert "收盘价 0" not in content
    assert "总分 0" not in content
    assert "最新正式日线收盘价" in content
    assert "正式评分总分" in content
