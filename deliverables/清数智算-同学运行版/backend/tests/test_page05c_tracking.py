"""PAGE-05C lifecycle, ownership, events, risks, and review persistence."""
from datetime import date

from tests.test_api_smoke import _build_client, _db_session_from_client, _login
from app.models.candidate import CandidateBatch, CandidateItem, RealizedOutcome
from app.models.tracking_record import TrackingEvent, TrackingRecord, TrackingReviewTask, TrackingRiskAlert
from app.models.user import User


def _headers(client, username="viewer", password="ViewerPass123"):
    return {"Authorization": f"Bearer {_login(client, username, password)}"}


def _create(client, headers):
    response = client.post("/api/tracking", headers=headers, json={"symbol": "600519", "tracking_type": "watch"})
    assert response.status_code == 200
    return response.json()["id"]


def test_tracking_create_is_idempotent_and_writes_one_added_event():
    client = _build_client()
    headers = _headers(client)
    record_id = _create(client, headers)
    duplicate = client.post("/api/tracking", headers=headers, json={"symbol": "600519", "tracking_type": "watch"})
    assert duplicate.status_code == 200 and duplicate.json()["duplicate"] is True
    events = client.get(f"/api/tracking/{record_id}/events", headers=headers).json()["items"]
    assert [item["event_type"] for item in events].count("tracking_added") == 1


def test_archive_is_soft_idempotent_and_default_list_excludes_record():
    client = _build_client()
    headers = _headers(client)
    record_id = _create(client, headers)
    first = client.delete(f"/api/tracking/{record_id}", headers=headers)
    second = client.delete(f"/api/tracking/{record_id}", headers=headers)
    assert first.status_code == second.status_code == 200
    assert first.json()["duplicate"] is False and second.json()["duplicate"] is True
    assert client.get("/api/tracking", headers=headers).json()["total"] == 0
    archived = client.get("/api/tracking?status=archived", headers=headers).json()
    assert archived["total"] == 1 and archived["items"][0]["id"] == record_id


def test_complete_is_distinct_from_archive_and_idempotent():
    client = _build_client()
    headers = _headers(client)
    record_id = _create(client, headers)
    first = client.post(f"/api/tracking/{record_id}/complete", headers=headers)
    second = client.post(f"/api/tracking/{record_id}/complete", headers=headers)
    assert first.json() == {"id": record_id, "status": "completed", "duplicate": False}
    assert second.json()["duplicate"] is True
    assert client.get("/api/tracking?status=completed", headers=headers).json()["total"] == 1
    assert client.get("/api/tracking?status=archived", headers=headers).json()["total"] == 0


def test_tracking_resources_are_user_scoped():
    client = _build_client()
    owner_headers = _headers(client)
    other_headers = _headers(client, "other", "OtherPass123")
    record_id = _create(client, owner_headers)
    assert client.get(f"/api/tracking/{record_id}/detail", headers=other_headers).status_code == 404
    assert client.delete(f"/api/tracking/{record_id}", headers=other_headers).status_code == 404
    assert client.get("/api/tracking", headers=other_headers).json()["total"] == 0


def test_risk_actions_are_persisted_and_convert_to_one_review_task():
    client = _build_client()
    headers = _headers(client)
    record_id = _create(client, headers)
    db, gen = _db_session_from_client(client)
    try:
        user = db.query(User).filter(User.username == "viewer").first()
        risk = TrackingRiskAlert(user_id=user.id, tracking_id=record_id, risk_type="outcome_deviation", severity="review", status="open", description="实际结果偏离历史情景，仅需人工复核。", dedupe_key="test-risk")
        db.add(risk)
        db.commit()
        db.refresh(risk)
        risk_id = risk.id
    finally:
        db.close()
        gen.close()
    first = client.patch(f"/api/tracking/risks/{risk_id}", headers=headers, json={"action": "convert_to_review"})
    second = client.patch(f"/api/tracking/risks/{risk_id}", headers=headers, json={"action": "convert_to_review"})
    assert first.status_code == second.status_code == 200
    detail = client.get(f"/api/tracking/{record_id}/detail", headers=headers).json()
    assert len([task for task in detail["review_tasks"] if task["horizon"] == 0]) == 1


def test_review_record_completes_owned_task_and_keeps_compatibility_fields():
    client = _build_client()
    headers = _headers(client)
    record_id = _create(client, headers)
    db, gen = _db_session_from_client(client)
    try:
        user = db.query(User).filter(User.username == "viewer").first()
        task = TrackingReviewTask(user_id=user.id, tracking_id=record_id, horizon=5, status="pending")
        db.add(task)
        db.commit()
        db.refresh(task)
        task_id = task.id
    finally:
        db.close()
        gen.close()
    saved = client.post(f"/api/tracking/{record_id}/reviews", headers=headers, json={"task_id": task_id, "conclusion": "样本结果已核对，继续观察数据稳定性。", "outcome_assessment": "within_range"})
    assert saved.status_code == 200
    repeated = client.post(f"/api/tracking/{record_id}/reviews", headers=headers, json={"task_id": task_id, "conclusion": "更新后的同一任务结论。"})
    assert repeated.status_code == 200 and repeated.json()["id"] == saved.json()["id"]
    detail = client.get(f"/api/tracking/{record_id}/detail", headers=headers).json()
    assert detail["record"]["review_status"] == "reviewed"
    assert detail["review_tasks"][0]["status"] == "completed"
    assert len(detail["reviews"]) == 1 and detail["reviews"][0]["conclusion"] == "更新后的同一任务结论。"


def test_invalid_lifecycle_and_risk_action_are_rejected():
    client = _build_client()
    headers = _headers(client)
    assert client.get("/api/tracking?status=deleted", headers=headers).status_code == 422
    record_id = _create(client, headers)
    assert client.patch("/api/tracking/risks/999", headers=headers, json={"action": "trade"}).status_code == 422
    assert client.patch(f"/api/tracking/{record_id}", headers=headers, json={"tracking_type": "auto_trade"}).status_code == 422


def test_candidate_snapshot_fields_flow_to_research_and_tracking_views():
    client = _build_client()
    headers = _headers(client)
    db, gen = _db_session_from_client(client)
    try:
        batch = CandidateBatch(
            research_date=date(2026, 7, 10), data_as_of=date(2026, 7, 10),
            strategy_version="open_gap_rules_v1", portfolio_mode="concentrated",
            status="ready", source_scope="A_SHARE", candidate_count=1,
        )
        db.add(batch)
        db.flush()
        candidate = CandidateItem(
            batch_id=batch.id, symbol="600519", stock_name="贵州茅台", rank=1,
            sector="食品饮料", positive_reasons=["研究日收盘结构保持强势"],
            data_status="available",
        )
        db.add(candidate)
        db.flush()
        db.add(RealizedOutcome(
            candidate_item_id=candidate.id, horizon="NEXT_OPEN",
            result_status="not_matured", return_protocol_version="v2",
            sample_protocol_version="v2", comparable_to_v2=True,
        ))
        db.commit()
        batch_id, candidate_id = batch.id, candidate.id
    finally:
        db.close()
        gen.close()

    research = client.post("/api/research-list", headers=headers, json={
        "symbol": "600519", "source_type": "system_candidate",
        "candidate_batch_id": batch_id, "candidate_item_id": candidate_id,
    })
    assert research.status_code == 200
    research_list = client.get("/api/research-list", headers=headers).json()
    assert research_list["items"][0]["sector"] == "食品饮料"

    tracked = client.post("/api/tracking", headers=headers, json={
        "symbol": "600519", "tracking_type": "simulated_position",
        "candidate_batch_id": batch_id, "candidate_item_id": candidate_id,
    })
    assert tracked.status_code == 200
    record = client.get("/api/tracking", headers=headers).json()["items"][0]
    assert record["candidate_research_date"] == "2026-07-10"
    assert record["sector"] == "食品饮料"
    assert record["candidate_reasons"] == ["研究日收盘结构保持强势"]
    assert record["next_open_outcome_status"] == "not_matured"
    refreshed_research = client.get("/api/research-list", headers=headers).json()["items"][0]
    assert refreshed_research["tracking_status"] == "simulated_position"
    assert refreshed_research["tracking_record_id"] == record["id"]
