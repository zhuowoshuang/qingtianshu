"""PAGE-04B regression coverage for report isolation and non-destructive archive."""
from tests.test_api_smoke import _build_client, _login


def test_report_list_is_user_scoped_and_has_pagination_contract():
    client = _build_client()
    headers = {"Authorization": f"Bearer {_login(client, 'viewer', 'ViewerPass123')}"}
    response = client.get("/api/reports?page=1&page_size=1", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1 and body["total_pages"] == 1
    assert body["items"][0]["id"] == 1
    assert body["items"][0]["category"] in {"daily_candidate", "stock_research", "strategy_validation"}


def test_archive_is_soft_and_hidden_from_default_list():
    client = _build_client()
    headers = {"Authorization": f"Bearer {_login(client, 'viewer', 'ViewerPass123')}"}
    archived = client.delete("/api/reports/1", headers=headers)
    assert archived.status_code == 200 and archived.json()["status"] == "archived"
    assert client.get("/api/reports", headers=headers).json()["items"] == []
    visible = client.get("/api/reports?archived=true", headers=headers)
    assert visible.status_code == 200 and visible.json()["items"][0]["id"] == 1
    detail = client.get("/api/reports/1", headers=headers)
    assert detail.status_code == 200 and detail.json()["id"] == 1


def test_archive_rejects_another_users_report():
    client = _build_client()
    headers = {"Authorization": f"Bearer {_login(client, 'viewer', 'ViewerPass123')}"}
    response = client.delete("/api/reports/2", headers=headers)
    assert response.status_code in (403, 404)


def test_restore_is_idempotent_and_user_scoped():
    client = _build_client()
    headers = {"Authorization": f"Bearer {_login(client, 'viewer', 'ViewerPass123')}"}
    assert client.delete("/api/reports/1", headers=headers).status_code == 200
    restored = client.post("/api/reports/1/restore", headers=headers)
    assert restored.status_code == 200
    assert restored.json() == {"id": 1, "status": "active", "archived_at": None, "duplicate": False}
    repeated = client.post("/api/reports/1/restore", headers=headers)
    assert repeated.status_code == 200 and repeated.json()["duplicate"] is True
    assert client.get("/api/reports", headers=headers).json()["items"][0]["id"] == 1
    assert client.get("/api/reports?archived=true", headers=headers).json()["items"] == []
    forbidden = client.post("/api/reports/2/restore", headers=headers)
    assert forbidden.status_code in (403, 404)


def test_report_snapshot_is_returned_from_persisted_content():
    client = _build_client()
    headers = {"Authorization": f"Bearer {_login(client, 'viewer', 'ViewerPass123')}"}
    first = client.get("/api/reports/1", headers=headers)
    second = client.get("/api/reports/1", headers=headers)
    assert first.status_code == second.status_code == 200
    assert first.json()["content_markdown"] == second.json()["content_markdown"]
    assert first.json()["content_markdown"].count("## 报告说明") == 1
    assert first.json()["content_markdown"].count("## 免责声明") <= 1
