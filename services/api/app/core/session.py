"""Session cookies: issued at sign-in and renewed while the user stays active."""

from datetime import UTC, datetime, timedelta

from fastapi import Request, Response

from app.core.config import get_settings
from app.core.security import create_access_token, new_csrf_token
from app.models import User


def set_session_cookies(
    response: Response,
    user: User,
    *,
    auth_time: int | None = None,
    csrf_token: str | None = None,
) -> datetime:
    s = get_settings()
    token, expires = create_access_token(
        user.id, user.role.value, user.token_version, auth_time=auth_time
    )
    max_age = max(int((expires - datetime.now(UTC)).total_seconds()), 0)
    common = {
        "max_age": max_age,
        "secure": s.cookie_secure,
        "samesite": s.cookie_samesite,
        "domain": s.cookie_domain,
        "path": "/",
    }
    response.set_cookie(s.access_cookie_name, token, httponly=True, **common)
    # Readable by the web app's JS so it can echo it in the X-CSRF-Token header. On renewal
    # the same value is kept so requests already prepared by the app (or queued offline)
    # still carry a matching header.
    response.set_cookie(
        s.csrf_cookie_name, csrf_token or new_csrf_token(), httponly=False, **common
    )
    return expires


def clear_session_cookies(response: Response) -> None:
    s = get_settings()
    for name in (s.access_cookie_name, s.csrf_cookie_name):
        response.delete_cookie(name, path="/", domain=s.cookie_domain)


def renew_if_due(request: Request, response: Response, user: User, claims: dict) -> None:
    """Sliding renewal: re-issue the cookie once it is older than the renewal interval,
    keeping the original sign-in time so the absolute limit still applies."""
    s = get_settings()
    now = datetime.now(UTC)
    issued = datetime.fromtimestamp(int(claims["iat"]), UTC)
    if now - issued < timedelta(minutes=s.session_renew_after_minutes):
        return
    auth_time = int(claims.get("auth_time", claims["iat"]))
    if now >= datetime.fromtimestamp(auth_time, UTC) + timedelta(days=s.session_absolute_days):
        return  # the current token runs out; the user signs in again
    csrf = request.cookies.get(s.csrf_cookie_name)
    set_session_cookies(response, user, auth_time=auth_time, csrf_token=csrf)
