"""Request dependencies: authentication, CSRF, role checks, device authentication."""

import uuid
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Header, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, forbidden
from app.core.security import constant_time_equals, decode_access_token, sha256_hex
from app.core.session import renew_if_due
from app.db.session import get_db
from app.models import Device, User
from app.models.enums import Role

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

DbSession = Annotated[Session, Depends(get_db)]


def _unauthenticated() -> AppError:
    return AppError(401, "not_authenticated", "Authentication required")


def verify_csrf(request: Request) -> None:
    """Double-submit cookie check for cookie-authenticated, state-changing requests."""
    if request.method in SAFE_METHODS:
        return
    settings = get_settings()
    cookie = request.cookies.get(settings.csrf_cookie_name)
    header = request.headers.get(settings.csrf_header_name)
    if not cookie or not header or not constant_time_equals(cookie, header):
        raise AppError(403, "csrf_failed", "Missing or invalid CSRF token")


def get_current_user(request: Request, response: Response, db: DbSession) -> User:
    settings = get_settings()
    token = request.cookies.get(settings.access_cookie_name)
    if not token:
        raise _unauthenticated()
    claims = decode_access_token(token)
    if not claims:
        raise _unauthenticated()
    try:
        user_id = uuid.UUID(claims["sub"])
    except (ValueError, KeyError) as exc:
        raise _unauthenticated() from exc
    user = db.get(User, user_id)
    # token_version lets logout-everywhere / password change revoke existing sessions.
    if not user or not user.is_active or user.token_version != claims.get("tv"):
        raise _unauthenticated()
    verify_csrf(request)
    request.state.user_id = user.id
    renew_if_due(request, response, user, claims)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: Role) -> Callable[[User], User]:
    def _checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise forbidden()
        return user

    return _checker


AdminUser = Annotated[User, Depends(require_roles(Role.ADMIN))]
FarmerOrAdmin = Annotated[User, Depends(require_roles(Role.FARMER, Role.ADMIN))]
OfficerOrAdmin = Annotated[User, Depends(require_roles(Role.OFFICER, Role.ADMIN))]


def get_authenticated_device(
    db: DbSession,
    x_device_key: Annotated[str | None, Header(alias="X-Device-Key")] = None,
) -> Device:
    """Authenticate a device by its per-device API key (sent over HTTPS)."""
    if not x_device_key or len(x_device_key) > 200:
        raise AppError(401, "device_not_authenticated", "Device credentials required")
    device = db.scalar(select(Device).where(Device.api_key_hash == sha256_hex(x_device_key)))
    if not device:
        raise AppError(401, "device_not_authenticated", "Invalid device credentials")
    if not device.is_active:
        raise AppError(403, "device_inactive", "Device is deactivated")
    return device


AuthenticatedDevice = Annotated[Device, Depends(get_authenticated_device)]
