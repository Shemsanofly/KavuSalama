"""Sliding sessions for users on intermittent networks: the sign-in is renewed while they keep
coming back, but never beyond the absolute limit, and revocation still works."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from conftest import new_client, register

from app.core.config import get_settings
from app.core.security import decode_access_token


def _forge(user: dict, *, issued_ago: timedelta, signed_in_ago: timedelta, tv: int = 0) -> str:
    """A token as the server would have issued it at an earlier time."""
    s = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": user["id"],
        "role": user["role"],
        "tv": tv,
        "auth_time": int((now - signed_in_ago).timestamp()),
        "iat": int((now - issued_ago).timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
        "jti": uuid.uuid4().hex[:16],
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def _client_with(token: str, csrf: str = "csrf-abc"):
    c = new_client()
    c.cookies.set("ks_access", token, domain="testserver.local")
    c.cookies.set("ks_csrf", csrf, domain="testserver.local")
    return c


def _set_cookies(response) -> dict[str, str]:
    return {h.split("=", 1)[0]: h for h in response.headers.get_list("set-cookie")}


def test_sign_in_lasts_a_week_by_default():
    c = new_client()
    user = register(c)
    claims = decode_access_token(c.cookies.get("ks_access"))
    assert claims["exp"] - claims["iat"] == 7 * 24 * 3600
    assert claims["auth_time"] == claims["iat"]
    assert user["role"] == "FARMER"  # registration signs the farmer in


def test_fresh_token_is_not_reissued_on_every_request():
    c = new_client()
    register(c)
    r = c.get("/api/v1/auth/me")
    assert r.status_code == 200 and "ks_access" not in _set_cookies(r)


def test_returning_user_gets_renewed_cookie_keeping_csrf_and_sign_in_time():
    c = new_client()
    user = register(c)
    old = _forge(user, issued_ago=timedelta(days=3), signed_in_ago=timedelta(days=10))
    returning = _client_with(old)
    r = returning.get("/api/v1/auth/me")
    assert r.status_code == 200
    cookies = _set_cookies(r)
    assert "ks_access" in cookies and "HttpOnly" in cookies["ks_access"]
    # Same CSRF value, so requests already prepared or queued by the app stay valid.
    assert cookies["ks_csrf"].startswith("ks_csrf=csrf-abc;")

    new = decode_access_token(returning.cookies.get("ks_access"))
    signed_in = datetime.now(UTC) - timedelta(days=10)
    assert abs(new["auth_time"] - signed_in.timestamp()) < 5  # sign-in time is carried forward
    assert new["exp"] - new["iat"] == 7 * 24 * 3600

    # A state-changing request with the original CSRF header still works after renewal.
    r = returning.patch("/api/v1/auth/me", json={"preferred_language": "en"})
    assert r.status_code == 200


def test_renewal_never_extends_past_the_absolute_limit():
    c = new_client()
    user = register(c)
    # Signed in 27 days ago: the renewed token ends at day 30, not 7 days from now.
    near_limit = _forge(user, issued_ago=timedelta(days=2), signed_in_ago=timedelta(days=27))
    returning = _client_with(near_limit)
    assert returning.get("/api/v1/auth/me").status_code == 200
    claims = decode_access_token(returning.cookies.get("ks_access"))
    limit = datetime.now(UTC) + timedelta(days=3)
    assert abs(claims["exp"] - limit.timestamp()) < 5

    # Past the limit: the current token is honoured until it expires, but not renewed.
    expired_sign_in = _forge(user, issued_ago=timedelta(days=5), signed_in_ago=timedelta(days=31))
    r = _client_with(expired_sign_in).get("/api/v1/auth/me")
    assert r.status_code == 200 and "ks_access" not in _set_cookies(r)


def test_revoked_session_is_not_renewed():
    c = new_client()
    user = register(c)
    stale = _forge(user, issued_ago=timedelta(days=3), signed_in_ago=timedelta(days=3), tv=99)
    r = _client_with(stale).get("/api/v1/auth/me")
    assert r.status_code == 401 and "ks_access" not in _set_cookies(r)
