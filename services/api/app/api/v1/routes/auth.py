from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession, verify_csrf
from app.core.config import get_settings
from app.core.errors import AppError, conflict
from app.core.logging import get_logger
from app.core.rate_limit import enforce
from app.core.security import (
    create_access_token,
    generate_reset_token,
    hash_password,
    needs_rehash,
    new_csrf_token,
    sha256_hex,
    verify_password,
)
from app.models import FarmerProfile, PasswordResetToken, User
from app.models.enums import Role
from app.schemas.auth import (
    ChangePasswordIn,
    ForgotPasswordIn,
    LoginIn,
    ProfileUpdateIn,
    RegisterIn,
    ResetPasswordIn,
    SessionOut,
    UserOut,
)
from app.schemas.common import Message
from app.services import audit
from app.services.users import find_user_by_identifier

router = APIRouter(prefix="/auth", tags=["auth"])
log = get_logger(__name__)


def _set_session_cookies(response: Response, user: User) -> datetime:
    s = get_settings()
    token, expires = create_access_token(user.id, user.role.value, user.token_version)
    max_age = int((expires - datetime.now(UTC)).total_seconds())
    common = {
        "max_age": max_age,
        "secure": s.cookie_secure,
        "samesite": s.cookie_samesite,
        "domain": s.cookie_domain,
        "path": "/",
    }
    response.set_cookie(s.access_cookie_name, token, httponly=True, **common)
    # Readable by the web app's JS so it can echo it in the X-CSRF-Token header.
    response.set_cookie(s.csrf_cookie_name, new_csrf_token(), httponly=False, **common)
    return expires


def _clear_session_cookies(response: Response) -> None:
    s = get_settings()
    for name in (s.access_cookie_name, s.csrf_cookie_name):
        response.delete_cookie(name, path="/", domain=s.cookie_domain)


@router.post("/register", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, request: Request, response: Response, db: DbSession):
    """Self-registration always creates a FARMER account. Officers and administrators are
    created by an administrator."""
    enforce(request, "auth", get_settings().rate_limit_auth_per_minute)
    user = User(
        full_name=payload.full_name.strip(),
        email=payload.email,
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        role=Role.FARMER,
        preferred_language=payload.preferred_language,
    )
    user.farmer_profile = FarmerProfile(
        region=payload.region, district=payload.district, village=payload.village
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise conflict(
            "account_exists", "An account with this email or phone already exists"
        ) from exc
    user.last_login_at = datetime.now(UTC)
    audit.record(
        db,
        action="user.register",
        entity_type="user",
        entity_id=user.id,
        actor_id=user.id,
        request=request,
    )
    db.commit()
    expires = _set_session_cookies(response, user)
    return SessionOut(user=UserOut.model_validate(user), expires_at=expires)


@router.post("/login", response_model=SessionOut)
def login(payload: LoginIn, request: Request, response: Response, db: DbSession):
    enforce(request, "auth", get_settings().rate_limit_auth_per_minute)
    user = find_user_by_identifier(db, payload.identifier)
    ok = verify_password(payload.password, user.password_hash if user else None)
    if not user or not ok:
        raise AppError(401, "invalid_credentials", "Incorrect email/phone or password")
    if not user.is_active:
        raise AppError(403, "account_disabled", "This account has been deactivated")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    user.last_login_at = datetime.now(UTC)
    db.commit()
    expires = _set_session_cookies(response, user)
    return SessionOut(user=UserOut.model_validate(user), expires_at=expires)


@router.post("/logout", response_model=Message)
def logout(request: Request, response: Response):
    # CSRF-protected so third-party sites cannot log users out; no auth required so an
    # expired session can still clear its cookies.
    if request.cookies.get(get_settings().access_cookie_name):
        verify_csrf(request)
    _clear_session_cookies(response)
    return Message(message="Logged out")


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    return user


@router.patch("/me", response_model=UserOut)
def update_me(payload: ProfileUpdateIn, user: CurrentUser, db: DbSession):
    data = payload.model_dump(exclude_unset=True)
    for f in ("full_name", "phone", "preferred_language"):
        if f in data and data[f] is not None:
            setattr(user, f, data[f])
    if data.get("notification_preferences") is not None:
        user.notification_preferences = {
            **user.notification_preferences,
            **data["notification_preferences"],
        }
    profile_fields = {"region", "district", "village", "farm_size_acres"} & data.keys()
    if profile_fields:
        if user.farmer_profile is None:
            user.farmer_profile = FarmerProfile()
        for f in profile_fields:
            setattr(user.farmer_profile, f, data[f])
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("phone_in_use", "This phone number is already in use") from exc
    db.refresh(user)
    return user


@router.post("/change-password", response_model=Message)
def change_password(
    payload: ChangePasswordIn,
    request: Request,
    response: Response,
    user: CurrentUser,
    db: DbSession,
):
    enforce(request, "auth", get_settings().rate_limit_auth_per_minute)
    if not verify_password(payload.current_password, user.password_hash):
        raise AppError(400, "invalid_current_password", "Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1  # sign out other sessions
    audit.record(
        db,
        action="user.change_password",
        entity_type="user",
        entity_id=user.id,
        actor_id=user.id,
        request=request,
    )
    db.commit()
    _set_session_cookies(response, user)
    return Message(message="Password changed")


@router.post("/forgot-password", response_model=Message)
def forgot_password(payload: ForgotPasswordIn, request: Request, db: DbSession):
    """Creates a one-time reset token.

    No email/SMS provider is integrated yet. In development the token is written to the
    server log; in production it is only stored (hashed) and an administrator can issue a
    reset token out-of-band. The response is identical whether or not the account exists.
    """
    s = get_settings()
    enforce(request, "auth", s.rate_limit_auth_per_minute)
    user = find_user_by_identifier(db, payload.identifier)
    if user and user.is_active:
        token, token_hash = generate_reset_token()
        now = datetime.now(UTC)
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=token_hash,
                expires_at=now + timedelta(minutes=s.password_reset_minutes),
                created_at=now,
            )
        )
        audit.record(
            db,
            action="user.password_reset_requested",
            entity_type="user",
            entity_id=user.id,
            request=request,
        )
        db.commit()
        if not s.is_production:
            log.warning(
                "DEV ONLY password reset token (no email/SMS provider configured)",
                user_id=str(user.id),
                reset_url=f"/reset-password?token={token}",
            )
    return Message(message="If an account exists, password reset instructions have been issued.")


@router.post("/reset-password", response_model=Message)
def reset_password(payload: ResetPasswordIn, request: Request, db: DbSession):
    enforce(request, "auth", get_settings().rate_limit_auth_per_minute)
    now = datetime.now(UTC)
    row = db.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == sha256_hex(payload.token))
        .with_for_update()
    )
    if not row or row.used_at is not None or row.expires_at < now:
        raise AppError(400, "invalid_reset_token", "The reset link is invalid or has expired")
    user = db.get(User, row.user_id)
    if not user or not user.is_active:
        raise AppError(400, "invalid_reset_token", "The reset link is invalid or has expired")
    row.used_at = now
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    audit.record(
        db,
        action="user.password_reset",
        entity_type="user",
        entity_id=user.id,
        actor_id=user.id,
        request=request,
    )
    db.commit()
    return Message(message="Password has been reset. You can now sign in.")
