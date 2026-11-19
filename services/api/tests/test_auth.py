from conftest import PASSWORD, login, make_user, new_client, register

from app.models.enums import Role


def test_register_sets_httponly_cookie_and_farmer_role(client):
    r = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Fictional Farmer",
            "email": "Mkulima@Example.com",
            "password": PASSWORD,
            "region": "Iringa",
        },
    )
    assert r.status_code == 201
    body = r.json()["user"]
    assert body["role"] == "FARMER"
    assert body["email"] == "mkulima@example.com"
    assert body["preferred_language"] == "sw"  # Kiswahili default
    assert body["farmer_profile"]["region"] == "Iringa"
    set_cookie = r.headers.get_list("set-cookie")
    access = next(c for c in set_cookie if c.startswith("ks_access="))
    csrf = next(c for c in set_cookie if c.startswith("ks_csrf="))
    assert "HttpOnly" in access and "SameSite=lax" in access
    assert "HttpOnly" not in csrf
    assert "password" not in str(body).lower()


def test_register_cannot_choose_admin_role(client):
    r = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Sneaky",
            "email": "x@example.com",
            "password": PASSWORD,
            "role": "ADMIN",
        },
    )
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "FARMER"


def test_register_with_phone_only_and_login_with_local_format(client):
    r = client.post(
        "/api/v1/auth/register",
        json={"full_name": "Phone Farmer", "phone": "0712 345 678", "password": PASSWORD},
    )
    assert r.status_code == 201
    assert r.json()["user"]["phone"] == "+255712345678"
    c2 = new_client()
    assert login(c2, "0712345678")["phone"] == "+255712345678"


def test_register_validation(client):
    r = client.post("/api/v1/auth/register", json={"full_name": "A B", "password": "short"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    r = client.post("/api/v1/auth/register", json={"full_name": "A B", "password": PASSWORD})
    assert r.status_code == 422  # neither email nor phone


def test_duplicate_registration(client):
    register(client, "dup@example.com")
    r = new_client().post(
        "/api/v1/auth/register",
        json={"full_name": "Again", "email": "dup@example.com", "password": PASSWORD},
    )
    assert r.status_code == 409


def test_login_wrong_password_and_me(client):
    register(client, "f@example.com")
    c = new_client()
    r = c.post("/api/v1/auth/login", json={"identifier": "f@example.com", "password": "nope1234"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"
    r = c.post("/api/v1/auth/login", json={"identifier": "ghost@example.com", "password": PASSWORD})
    assert r.status_code == 401
    login(c, "f@example.com")
    assert c.get("/api/v1/auth/me").json()["email"] == "f@example.com"


def test_protected_endpoints_require_auth(client):
    for path in ("/api/v1/auth/me", "/api/v1/batches", "/api/v1/dashboard", "/api/v1/alerts"):
        assert client.get(path).status_code == 401


def test_csrf_required_for_state_changes(farmer_client):
    body = {"crop_type": "MAIZE", "harvest_date": "2026-10-01", "storage_location": "Store A"}
    r = farmer_client.post("/api/v1/batches", json=body, headers={"X-CSRF-Token": "forged"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    assert farmer_client.post("/api/v1/batches", json=body).status_code == 201


def test_logout_clears_session(farmer_client):
    assert farmer_client.post("/api/v1/auth/logout").status_code == 200
    assert farmer_client.get("/api/v1/auth/me").status_code == 401


def test_change_password_revokes_other_sessions(farmer_client):
    other = new_client()
    login(other, farmer_client.user["email"])
    r = farmer_client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "New-password-456"},
    )
    assert r.status_code == 200
    assert farmer_client.get("/api/v1/auth/me").status_code == 200  # fresh cookie
    assert other.get("/api/v1/auth/me").status_code == 401


def test_password_reset_flow(admin_client):
    target = make_user(Role.FARMER, "reset@example.com")
    anon = new_client()
    r = anon.post("/api/v1/auth/forgot-password", json={"identifier": "reset@example.com"})
    generic = r.json()["message"]
    r2 = anon.post("/api/v1/auth/forgot-password", json={"identifier": "nobody@example.com"})
    assert r.status_code == r2.status_code == 200 and r2.json()["message"] == generic

    token = admin_client.post(f"/api/v1/admin/users/{target.id}/reset-token").json()["reset_token"]
    r = anon.post(
        "/api/v1/auth/reset-password", json={"token": token, "new_password": "Brand-new-789"}
    )
    assert r.status_code == 200
    r = anon.post(
        "/api/v1/auth/reset-password", json={"token": token, "new_password": "Brand-new-789"}
    )
    assert r.status_code == 400  # single use
    r = anon.post(
        "/api/v1/auth/login", json={"identifier": "reset@example.com", "password": "Brand-new-789"}
    )
    assert r.status_code == 200


def test_deactivated_user_cannot_use_session(admin_client, farmer_client):
    r = admin_client.patch(
        f"/api/v1/admin/users/{farmer_client.user['id']}", json={"is_active": False}
    )
    assert r.status_code == 200
    assert farmer_client.get("/api/v1/auth/me").status_code == 401


def test_rate_limiting(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "rate_limit_auth_per_minute", 3)
    codes = [
        client.post(
            "/api/v1/auth/login", json={"identifier": "a@example.com", "password": "x"}
        ).status_code
        for _ in range(5)
    ]
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]


def test_profile_update_language(farmer_client):
    r = farmer_client.patch(
        "/api/v1/auth/me",
        json={
            "preferred_language": "en",
            "notification_preferences": {"sms": True},
            "village": "Kijiji",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["preferred_language"] == "en"
    assert body["notification_preferences"]["sms"] is True
    assert body["farmer_profile"]["village"] == "Kijiji"
