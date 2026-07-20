from app.api.auth import settings
from tests.test_api_smoke import _build_client


def test_login_uses_httponly_cookie_and_logout_revokes_browser_session():
    client = _build_client()
    response = client.post("/api/auth/login", json={"identifier": "viewer", "password": "ViewerPass123"})
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert settings.AUTH_COOKIE_NAME.lower() in cookie
    assert "httponly" in cookie and "samesite=lax" in cookie

    me = client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["username"] == "viewer"
    logged_out = client.post("/api/auth/logout")
    assert logged_out.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_registration_capability_and_fail_closed_switch(monkeypatch):
    client = _build_client()
    monkeypatch.setattr(settings, "PUBLIC_REGISTRATION_ENABLED", False)
    capability = client.get("/api/auth/capabilities")
    assert capability.status_code == 200
    assert capability.json() == {"registration_enabled": False, "phone_verification_enabled": False}
    blocked = client.post(
        "/api/auth/register",
        json={"phone": "13800138000", "user_id": "new_user", "password": "StrongPass123", "confirm_password": "StrongPass123"},
    )
    assert blocked.status_code == 403


def test_user_can_change_password_with_current_password_only():
    client = _build_client()
    assert client.post("/api/auth/login", json={"identifier": "viewer", "password": "ViewerPass123"}).status_code == 200
    weak = client.post("/api/auth/change-password", json={"current_password": "ViewerPass123", "new_password": "weak"})
    assert weak.status_code == 400
    wrong = client.post("/api/auth/change-password", json={"current_password": "wrong", "new_password": "NewViewerPass123"})
    assert wrong.status_code == 400
    changed = client.post(
        "/api/auth/change-password",
        json={"current_password": "ViewerPass123", "new_password": "NewViewerPass123"},
    )
    assert changed.status_code == 200
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"identifier": "viewer", "password": "ViewerPass123"}).status_code == 401
    assert client.post("/api/auth/login", json={"identifier": "viewer", "password": "NewViewerPass123"}).status_code == 200
