import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, CurrentUser, DbSession
from app.core.config import get_settings
from app.core.errors import bad_request, conflict, not_found
from app.core.security import generate_reset_token, hash_password
from app.jobs.monitor import run_checks
from app.models import AuditLog, CropCriteria, FarmerProfile, PasswordResetToken, User
from app.models.enums import Role
from app.schemas.auth import AdminUserCreateIn, AdminUserUpdateIn, ResetTokenOut, UserOut
from app.schemas.common import Page
from app.schemas.other import AuditLogOut, CropCriteriaOut, CropCriteriaUpdateIn
from app.services import audit, notifications

router = APIRouter(tags=["administration"])


# ------------------------------------------------------------------ users


@router.get("/admin/users", response_model=Page[UserOut])
def list_users(
    admin: AdminUser,
    db: DbSession,
    role: Role | None = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    query = select(User)
    if role:
        query = query.where(User.role == role)
    if q:
        like = f"%{q.strip()}%"
        query = query.where(
            or_(User.full_name.ilike(like), User.email.ilike(like), User.phone.ilike(like))
        )
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(User.created_at.desc()).limit(limit).offset(offset)).all()
    return Page(items=rows, total=total or 0, limit=limit, offset=offset)


@router.post("/admin/users", response_model=UserOut, status_code=201)
def create_user(payload: AdminUserCreateIn, request: Request, admin: AdminUser, db: DbSession):
    user = User(
        full_name=payload.full_name.strip(),
        email=payload.email,
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        role=payload.role,
        preferred_language=payload.preferred_language,
    )
    if payload.role == Role.FARMER:
        user.farmer_profile = FarmerProfile(
            region=payload.region, district=payload.district, village=payload.village
        )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("account_exists", "An account with this email or phone exists") from exc
    audit.record(
        db,
        action="admin.user_create",
        entity_type="user",
        entity_id=user.id,
        actor_id=admin.id,
        request=request,
        details={"role": payload.role.value},
    )
    db.commit()
    return user


@router.patch("/admin/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdateIn,
    request: Request,
    admin: AdminUser,
    db: DbSession,
):
    user = db.get(User, user_id)
    if not user:
        raise not_found("User")
    data = payload.model_dump(exclude_unset=True)
    if user.id == admin.id and (
        data.get("is_active") is False or ("role" in data and data["role"] != Role.ADMIN)
    ):
        raise bad_request("self_lockout", "Administrators cannot demote or deactivate themselves")
    changed = {}
    for k, v in data.items():
        if v is not None and getattr(user, k) != v:
            changed[k] = {"from": str(getattr(user, k)), "to": str(v)}
            setattr(user, k, v)
    if "role" in changed or "is_active" in changed:
        user.token_version += 1  # force re-login with new permissions
    if changed:
        audit.record(
            db,
            action="admin.user_update",
            entity_type="user",
            entity_id=user.id,
            actor_id=admin.id,
            request=request,
            details=changed,
        )
    db.commit()
    return user


@router.post("/admin/users/{user_id}/reset-token", response_model=ResetTokenOut)
def issue_reset_token(user_id: uuid.UUID, request: Request, admin: AdminUser, db: DbSession):
    """Out-of-band password reset while no SMS/email provider is integrated: the
    administrator gives the one-time link to the verified account holder in person."""
    user = db.get(User, user_id)
    if not user:
        raise not_found("User")
    token, token_hash = generate_reset_token()
    now = datetime.now(UTC)
    expires = now + timedelta(minutes=get_settings().password_reset_minutes)
    db.add(
        PasswordResetToken(
            user_id=user.id, token_hash=token_hash, expires_at=expires, created_at=now
        )
    )
    audit.record(
        db,
        action="admin.issue_reset_token",
        entity_type="user",
        entity_id=user.id,
        actor_id=admin.id,
        request=request,
    )
    db.commit()
    return ResetTokenOut(
        reset_token=token,
        expires_at=expires,
        note="Share only with the verified account holder. Valid once.",
    )


# ------------------------------------------------------------------ crop criteria


@router.get("/crop-criteria", response_model=list[CropCriteriaOut])
def list_criteria(user: CurrentUser, db: DbSession):
    return db.scalars(select(CropCriteria).order_by(CropCriteria.crop_type)).all()


@router.patch("/admin/crop-criteria/{criteria_id}", response_model=CropCriteriaOut)
def update_criteria(
    criteria_id: uuid.UUID,
    payload: CropCriteriaUpdateIn,
    request: Request,
    admin: AdminUser,
    db: DbSession,
):
    row = db.get(CropCriteria, criteria_id)
    if not row:
        raise not_found("Crop criteria")
    data = payload.model_dump(exclude_unset=True)
    clear_temp = data.pop("clear_max_storage_temp", False)
    before = {
        k: str(getattr(row, k)) for k in list(data) + (["max_storage_temp_c"] if clear_temp else [])
    }
    value_fields = {
        "max_storage_moisture_pct",
        "moisture_valid_min_pct",
        "moisture_valid_max_pct",
        "humidity_warning_pct",
        "humidity_exposure_hours",
        "max_storage_temp_c",
        "stale_after_minutes",
        "moisture_sample_spread_pct",
    }
    values_changed = False
    for k, v in data.items():
        if v is None:
            continue
        if k in value_fields and getattr(row, k) != v:
            values_changed = True
        setattr(row, k, v)
    if clear_temp:
        row.max_storage_temp_c = None
        values_changed = True
    if not (row.moisture_valid_min_pct < row.max_storage_moisture_pct < row.moisture_valid_max_pct):
        raise bad_request("invalid_ranges", "Require valid_min < max_storage_moisture < valid_max")
    if values_changed:
        row.version += 1
        if "is_validated" not in data:
            row.is_validated = False  # changed values need re-validation
    row.updated_by_id = admin.id
    audit.record(
        db,
        action="admin.crop_criteria_update",
        entity_type="crop_criteria",
        entity_id=row.id,
        actor_id=admin.id,
        request=request,
        details={
            "before": before,
            "after": {k: str(v) for k, v in data.items()},
            "version": row.version,
        },
    )
    db.commit()
    return row


# ------------------------------------------------------------------ audit & ops


@router.get("/admin/audit-logs", response_model=Page[AuditLogOut])
def audit_logs(
    admin: AdminUser,
    db: DbSession,
    action: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    q = select(AuditLog)
    if action:
        q = q.where(AuditLog.action.ilike(f"{action}%"))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)).all()
    actor_ids = {r.actor_id for r in rows if r.actor_id}
    names = (
        dict(db.execute(select(User.id, User.full_name).where(User.id.in_(actor_ids))).all())
        if actor_ids
        else {}
    )
    items = [
        AuditLogOut.model_validate(r).model_copy(update={"actor_name": names.get(r.actor_id)})
        for r in rows
    ]
    return Page(items=items, total=total or 0, limit=limit, offset=offset)


@router.post("/admin/monitor/run")
def run_monitor(request: Request, admin: AdminUser, db: DbSession):
    """Run stale-data and device-offline checks immediately (they also run periodically)."""
    summary = run_checks(db)
    if notifications.sms_available():
        summary["sms"] = notifications.dispatch_pending(db)
    return summary
