import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, CurrentUser, DbSession
from app.core.errors import bad_request, conflict, not_found
from app.core.security import generate_device_key
from app.models import Device, DeviceAssignment, GrainBatch, Measurement, User
from app.models.enums import BatchStatus, Role
from app.repositories.access import visible_devices
from app.schemas.common import Page
from app.schemas.measurement import MeasurementOut
from app.schemas.other import (
    DeviceAssignIn,
    DeviceCreateIn,
    DeviceCredentialsOut,
    DeviceOut,
    DeviceUpdateIn,
)
from app.services import audit
from app.services.batches import device_connection_status
from app.services.indicator import DeviceIndicatorOut, compute_indicator

router = APIRouter(prefix="/devices", tags=["devices"])


def _out(db, devices: list[Device]) -> list[DeviceOut]:
    ids = [d.id for d in devices]
    assignments = (
        {
            a.device_id: a
            for a in db.scalars(
                select(DeviceAssignment).where(
                    DeviceAssignment.device_id.in_(ids), DeviceAssignment.unassigned_at.is_(None)
                )
            ).all()
        }
        if ids
        else {}
    )
    batch_codes = (
        dict(
            db.execute(
                select(GrainBatch.id, GrainBatch.batch_code).where(
                    GrainBatch.id.in_([a.batch_id for a in assignments.values()])
                )
            ).all()
        )
        if assignments
        else {}
    )
    owner_ids = {d.owner_id for d in devices if d.owner_id}
    owners = (
        dict(db.execute(select(User.id, User.full_name).where(User.id.in_(owner_ids))).all())
        if owner_ids
        else {}
    )
    now = datetime.now(UTC)
    result = []
    for d in devices:
        a = assignments.get(d.id)
        result.append(
            DeviceOut.model_validate(d).model_copy(
                update={
                    "connection_status": device_connection_status(d, now),
                    "assigned_batch_id": a.batch_id if a else None,
                    "assigned_batch_code": batch_codes.get(a.batch_id) if a else None,
                    "owner_name": owners.get(d.owner_id),
                }
            )
        )
    return result


def _get_device(db, user, device_id: uuid.UUID) -> Device:
    device = db.scalar(visible_devices(user).where(Device.id == device_id))
    if not device:
        raise not_found("Device")
    return device


def _validate_owner(db, owner_id: uuid.UUID | None) -> None:
    if owner_id is None:
        return
    owner = db.get(User, owner_id)
    if not owner or owner.role != Role.FARMER:
        raise bad_request("invalid_owner", "owner_id must refer to a farmer account")


@router.get("", response_model=Page[DeviceOut])
def list_devices(
    user: CurrentUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    q = visible_devices(user)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Device.device_code).limit(limit).offset(offset)).all()
    return Page(items=_out(db, list(rows)), total=total or 0, limit=limit, offset=offset)


@router.post("", response_model=DeviceCredentialsOut, status_code=201)
def register_device(payload: DeviceCreateIn, request: Request, admin: AdminUser, db: DbSession):
    """Administrators register a device and receive its API key exactly once."""
    _validate_owner(db, payload.owner_id)
    key, key_hash, prefix = generate_device_key()
    device = Device(
        **payload.model_dump(),
        api_key_hash=key_hash,
        api_key_prefix=prefix,
        credentials_rotated_at=datetime.now(UTC),
    )
    db.add(device)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise conflict(
            "device_exists", "Device code or IoTDA device id already registered"
        ) from exc
    audit.record(
        db,
        action="device.register",
        entity_type="device",
        entity_id=device.id,
        actor_id=admin.id,
        request=request,
        details={"device_code": device.device_code, "simulator": device.is_simulator},
    )
    db.commit()
    return DeviceCredentialsOut(device=_out(db, [device])[0], api_key=key)


@router.get("/{device_id}", response_model=DeviceOut)
def get_device(device_id: uuid.UUID, user: CurrentUser, db: DbSession):
    return _out(db, [_get_device(db, user, device_id)])[0]


@router.patch("/{device_id}", response_model=DeviceOut)
def update_device(
    device_id: uuid.UUID,
    payload: DeviceUpdateIn,
    request: Request,
    admin: AdminUser,
    db: DbSession,
):
    device = _get_device(db, admin, device_id)
    data = payload.model_dump(exclude_unset=True)
    if "owner_id" in data:
        _validate_owner(db, data["owner_id"])
    for k, v in data.items():
        setattr(device, k, v)
    audit.record(
        db,
        action="device.update",
        entity_type="device",
        entity_id=device.id,
        actor_id=admin.id,
        request=request,
        details={k: str(v) for k, v in data.items()},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("device_exists", "IoTDA device id already registered") from exc
    return _out(db, [device])[0]


@router.get("/{device_id}/indicator", response_model=DeviceIndicatorOut)
def device_indicator(device_id: uuid.UUID, user: CurrentUser, db: DbSession):
    """What the device's LEDs, buzzer and OLED are showing (same logic the device polls)."""
    return compute_indicator(db, _get_device(db, user, device_id))


@router.post("/{device_id}/credentials", response_model=DeviceCredentialsOut)
def rotate_credentials(device_id: uuid.UUID, request: Request, admin: AdminUser, db: DbSession):
    device = _get_device(db, admin, device_id)
    key, key_hash, prefix = generate_device_key()
    device.api_key_hash, device.api_key_prefix = key_hash, prefix
    device.credentials_rotated_at = datetime.now(UTC)
    audit.record(
        db,
        action="device.rotate_credentials",
        entity_type="device",
        entity_id=device.id,
        actor_id=admin.id,
        request=request,
    )
    db.commit()
    return DeviceCredentialsOut(device=_out(db, [device])[0], api_key=key)


@router.post("/{device_id}/assign", response_model=DeviceOut)
def assign_device(
    device_id: uuid.UUID,
    payload: DeviceAssignIn,
    request: Request,
    user: CurrentUser,
    db: DbSession,
):
    """Pair a device with a batch (or unpair with batch_id=null).

    Administrators can pair any device; farmers can pair devices assigned to them with
    their own batches."""
    if user.role == Role.OFFICER:
        raise not_found("Device")
    device = _get_device(db, user, device_id)
    now = datetime.now(UTC)
    batch = None
    if payload.batch_id:
        batch = db.get(GrainBatch, payload.batch_id)
        if not batch or (user.role == Role.FARMER and batch.owner_id != user.id):
            raise not_found("Batch")
        if batch.status == BatchStatus.CLOSED:
            raise conflict("batch_closed", "Cannot assign a device to a closed batch")
        if device.owner_id and device.owner_id != batch.owner_id:
            raise conflict("owner_mismatch", "Device belongs to a different farmer")
    current = db.scalar(
        select(DeviceAssignment)
        .where(DeviceAssignment.device_id == device.id, DeviceAssignment.unassigned_at.is_(None))
        .with_for_update()
    )
    if current and batch and current.batch_id == batch.id:
        return _out(db, [device])[0]
    if current:
        current.unassigned_at = now
    if batch:
        other = db.scalar(
            select(DeviceAssignment)
            .where(DeviceAssignment.batch_id == batch.id, DeviceAssignment.unassigned_at.is_(None))
            .with_for_update()
        )
        if other:
            other.unassigned_at = now
        db.flush()
        db.add(
            DeviceAssignment(
                device_id=device.id,
                batch_id=batch.id,
                assigned_by_id=user.id,
                assigned_at=now,
                notes=payload.notes,
            )
        )
        if device.owner_id is None:
            device.owner_id = batch.owner_id
    audit.record(
        db,
        action="device.assign" if batch else "device.unassign",
        entity_type="device",
        entity_id=device.id,
        actor_id=user.id,
        request=request,
        details={"batch_id": str(batch.id) if batch else None},
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("assignment_conflict", "Assignment changed concurrently, retry") from exc
    return _out(db, [device])[0]


@router.get("/{device_id}/measurements", response_model=Page[MeasurementOut])
def device_measurements(
    device_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=5000)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    device = _get_device(db, user, device_id)
    q = select(Measurement).where(Measurement.device_id == device.id)
    if user.role == Role.FARMER:
        # Only readings recorded against the farmer's own batches.
        q = q.where(
            Measurement.batch_id.in_(select(GrainBatch.id).where(GrainBatch.owner_id == user.id))
        )
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Measurement.measured_at.desc()).limit(limit).offset(offset)).all()
    return Page(items=rows, total=total or 0, limit=limit, offset=offset)
