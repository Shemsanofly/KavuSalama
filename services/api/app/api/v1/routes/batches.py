import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

import httpx
from fastapi import APIRouter, BackgroundTasks, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession, FarmerOrAdmin
from app.core.config import get_settings
from app.core.errors import AppError, bad_request, conflict, forbidden, not_found
from app.core.rate_limit import limiter
from app.models import BatchShare, GrainBatch, Inspection, Measurement, User
from app.models.enums import BatchStatus, MeasurementSource, QualityStatus, Role
from app.repositories.access import (
    can_edit_batch,
    get_editable_batch,
    get_visible_batch,
    visible_batches,
)
from app.rules import engine
from app.schemas.batch import (
    AssistantIn,
    BatchCreateIn,
    BatchDetailOut,
    BatchOut,
    BatchUpdateIn,
    InspectionIn,
    InspectionOut,
    MoistureEvaluation,
    ShareIn,
)
from app.schemas.common import Message, Page
from app.schemas.measurement import IngestResultOut, ManualMeasurementIn, MeasurementOut
from app.services import assistant, audit, insights, notifications, telemetry
from app.services import batches as batch_service
from app.services.criteria import get_criteria_row, to_engine
from app.services.users import find_user_by_identifier

router = APIRouter(prefix="/batches", tags=["batches"])


def _detail(db, user: User, batch: GrainBatch) -> BatchDetailOut:
    summary = batch_service.build_summaries(db, [batch])[0]
    criteria_row = get_criteria_row(db, str(batch.crop_type))
    evaluation = None
    latest = summary.latest
    if latest and latest.grain_moisture_pct is not None:
        m = db.scalar(
            select(Measurement)
            .where(
                Measurement.batch_id == batch.id,
                Measurement.grain_moisture_pct.is_not(None),
                Measurement.quality_status != QualityStatus.INVALID,
            )
            .order_by(Measurement.measured_at.desc())
            .limit(1)
        )
        result = engine.evaluate_moisture(
            to_engine(criteria_row), m.grain_moisture_pct, m.quality_status == QualityStatus.VALID
        )
        if result:
            evaluation = MoistureEvaluation(
                status=result.status.value,
                severity=result.severity.value,
                triggering_condition=result.triggering_condition,
                title=result.title,
                explanation=result.explanation,
                recommended_action=result.recommended_action,
                rule_version=result.rule_version,
            )
    editable = can_edit_batch(user, batch)
    shared_with = []
    if editable:
        shared_with = [
            {
                "officer_id": str(s.officer_id),
                "officer_name": s.officer.full_name,
                "shared_at": s.created_at.isoformat(),
            }
            for s in batch.shares
        ]
    return BatchDetailOut(
        **summary.model_dump(),
        moisture_evaluation=evaluation,
        criteria_max_moisture_pct=criteria_row.max_storage_moisture_pct,
        criteria_validated=criteria_row.is_validated,
        shared_with=shared_with,
        allowed_transitions=sorted(batch_service.ALLOWED_TRANSITIONS[batch.status])
        if editable
        else [],
        can_edit=editable,
    )


@router.get("", response_model=Page[BatchOut])
def list_batches(
    user: CurrentUser,
    db: DbSession,
    status_filter: Annotated[BatchStatus | None, Query(alias="status")] = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    query = visible_batches(user)
    if status_filter:
        query = query.where(GrainBatch.status == status_filter)
    if q:
        like = f"%{q.strip()}%"
        query = query.where(
            or_(GrainBatch.batch_code.ilike(like), GrainBatch.storage_location.ilike(like))
        )
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(
        query.order_by(GrainBatch.created_at.desc()).limit(limit).offset(offset)
    ).all()
    return Page(
        items=batch_service.build_summaries(db, rows),
        total=total or 0,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=BatchDetailOut, status_code=status.HTTP_201_CREATED)
def create_batch(
    payload: BatchCreateIn,
    request: Request,
    response: Response,
    user: FarmerOrAdmin,
    db: DbSession,
):
    owner_id = user.id
    if user.role == Role.ADMIN and payload.owner_id:
        owner = db.get(User, payload.owner_id)
        if not owner or owner.role != Role.FARMER:
            raise bad_request("invalid_owner", "owner_id must refer to a farmer account")
        owner_id = owner.id
    elif payload.owner_id and payload.owner_id != user.id:
        raise forbidden("Farmers can only create their own batches")

    if payload.id:
        existing = db.get(GrainBatch, payload.id)
        if existing:
            if existing.owner_id != owner_id:
                raise conflict("id_conflict", "A batch with this id already exists")
            response.status_code = status.HTTP_200_OK  # idempotent replay (offline sync)
            return _detail(db, user, existing)

    get_criteria_row(db, payload.crop_type.value)  # crop must be configured
    batch = GrainBatch(
        id=payload.id or uuid.uuid4(),
        batch_code=batch_service.generate_batch_code(db, payload.crop_type.value),
        owner_id=owner_id,
        crop_type=payload.crop_type,
        harvest_date=payload.harvest_date,
        quantity_value=payload.quantity_value,
        quantity_unit=payload.quantity_unit,
        storage_location=payload.storage_location.strip(),
        notes=payload.notes,
        status=BatchStatus.REGISTERED,
    )
    db.add(batch)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise conflict("id_conflict", "A batch with this id already exists") from exc
    audit.record(
        db,
        action="batch.create",
        entity_type="grain_batch",
        entity_id=batch.id,
        actor_id=user.id,
        request=request,
    )
    db.commit()
    return _detail(db, user, batch)


@router.get("/{batch_id}", response_model=BatchDetailOut)
def get_batch(batch_id: uuid.UUID, user: CurrentUser, db: DbSession):
    return _detail(db, user, get_visible_batch(db, user, batch_id))


@router.patch("/{batch_id}", response_model=BatchDetailOut)
def update_batch(
    batch_id: uuid.UUID,
    payload: BatchUpdateIn,
    request: Request,
    user: CurrentUser,
    db: DbSession,
):
    batch = get_editable_batch(db, user, batch_id)
    data = payload.model_dump(exclude_unset=True)
    expected = data.pop("expected_updated_at", None)
    if expected is not None and abs((batch.updated_at - expected).total_seconds()) > 0.001:
        if _already_applied(batch, data):
            return _detail(db, user, batch)  # replay of an edit that already reached the server
        raise conflict(
            "edit_conflict",
            "The batch was changed by someone else after this edit was prepared",
            {"current_updated_at": batch.updated_at.isoformat()},
        )
    if batch.status == BatchStatus.CLOSED and set(data) - {"notes"}:
        raise conflict("batch_closed", "A closed batch can only have its notes changed")
    new_status = data.pop("status", None)
    for field, value in data.items():
        if field == "storage_location" and value:
            value = value.strip()
        if value is None and field in ("harvest_date", "storage_location", "quantity_unit"):
            continue
        setattr(batch, field, value)
    if new_status:
        old = batch.status
        batch_service.change_status(batch, new_status)
        if old != batch.status:
            audit.record(
                db,
                action="batch.status_change",
                entity_type="grain_batch",
                entity_id=batch.id,
                actor_id=user.id,
                request=request,
                details={"from": old.value, "to": batch.status.value},
            )
    db.commit()
    return _detail(db, user, batch)


def _already_applied(batch: GrainBatch, data: dict) -> bool:
    for field, value in data.items():
        current = getattr(batch, field)
        if field == "storage_location" and value:
            value = value.strip()
        if field == "quantity_value" and value is not None and current is not None:
            if Decimal(str(value)) != Decimal(str(current)):
                return False
        elif current != value:
            return False
    return bool(data)


@router.delete("/{batch_id}", response_model=Message)
def delete_batch(batch_id: uuid.UUID, request: Request, user: CurrentUser, db: DbSession):
    batch = get_editable_batch(db, user, batch_id)
    has_measurements = db.scalar(
        select(func.count()).select_from(Measurement).where(Measurement.batch_id == batch.id)
    )
    if has_measurements:
        raise conflict(
            "batch_has_measurements",
            "This batch has measurement history. Close it instead of deleting it.",
        )
    if batch_service.active_assignment_for_batch(db, batch.id):
        raise conflict("batch_has_device", "Unassign the monitoring device first")
    audit.record(
        db,
        action="batch.delete",
        entity_type="grain_batch",
        entity_id=batch.id,
        actor_id=user.id,
        request=request,
        details={"batch_code": batch.batch_code},
    )
    db.delete(batch)
    db.commit()
    return Message(message="Batch deleted")


# ------------------------------------------------------------------ measurements


@router.get("/{batch_id}/measurements", response_model=Page[MeasurementOut])
def batch_measurements(
    batch_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
    source: MeasurementSource | None = None,
    moisture_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=5000)] = 500,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    batch = get_visible_batch(db, user, batch_id)
    query = select(Measurement).where(Measurement.batch_id == batch.id)
    if start:
        query = query.where(Measurement.measured_at >= start)
    if end:
        query = query.where(Measurement.measured_at <= end)
    if source:
        query = query.where(Measurement.source == source)
    if moisture_only:
        query = query.where(Measurement.grain_moisture_pct.is_not(None))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(
        query.order_by(Measurement.measured_at.desc()).limit(limit).offset(offset)
    ).all()
    return Page(items=rows, total=total or 0, limit=limit, offset=offset)


@router.post(
    "/{batch_id}/measurements/manual",
    response_model=IngestResultOut,
    status_code=status.HTTP_201_CREATED,
)
def manual_measurement(
    batch_id: uuid.UUID,
    payload: ManualMeasurementIn,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    background: BackgroundTasks,
):
    batch = get_editable_batch(db, user, batch_id)
    moisture = payload.grain_moisture_pct
    raw = None
    if payload.samples:
        moisture = (sum(payload.samples) / len(payload.samples)).quantize(Decimal("0.01"))
        raw = {
            "assessment": {
                "samples": [str(s) for s in payload.samples],
                "meter_model": payload.meter_model,
            }
        }
    elif payload.meter_model:
        raw = {"assessment": {"meter_model": payload.meter_model}}
    obs = telemetry.Observation(
        event_id=payload.event_id or f"manual-{uuid.uuid4()}",
        measured_at=payload.measured_at,
        grain_moisture_pct=moisture,
        samples=list(payload.samples) if payload.samples else None,
        raw=raw,
        temperature_c=payload.temperature_c,
        relative_humidity_pct=payload.relative_humidity_pct,
        moisture_method=payload.moisture_method,
        note=payload.note,
    )
    result = telemetry.record_manual_measurement(db, user, batch, obs)
    if result.alerts_raised:
        background.add_task(notifications.dispatch_in_background)
    if result.status == "duplicate":
        response.status_code = status.HTTP_200_OK
    return result


@router.get("/{batch_id}/insights")
def batch_insights(batch_id: uuid.UUID, user: CurrentUser, db: DbSession):
    """Equilibrium moisture of the store air and drying-time estimate (built-in model or
    Huawei ModelArts). Estimates only: they never change status or alerts."""
    return insights.batch_insights(db, get_visible_batch(db, user, batch_id))


@router.post("/{batch_id}/assistant")
def batch_assistant(
    batch_id: uuid.UUID, payload: AssistantIn, request: Request, user: CurrentUser, db: DbSession
):
    """AI explanation of the batch's situation (Huawei ModelArts Studio). Off by default."""
    if not assistant.assistant_available():
        raise AppError(404, "assistant_disabled", "The AI assistant is not configured")
    batch = get_visible_batch(db, user, batch_id)
    s = get_settings()
    if not limiter.hit(f"assistant:{user.id}", s.rate_limit_assistant_per_minute):
        raise AppError(429, "rate_limited", "Too many assistant requests. Try again shortly.")
    lang = (payload.language or user.preferred_language).value
    try:
        return assistant.explain(db, batch, lang, payload.question)
    except httpx.HTTPError as exc:
        raise AppError(503, "assistant_unavailable", "The AI assistant is unavailable") from exc


# ------------------------------------------------------------------ sharing


@router.post("/{batch_id}/shares", response_model=Message, status_code=201)
def share_batch(
    batch_id: uuid.UUID, payload: ShareIn, request: Request, user: CurrentUser, db: DbSession
):
    batch = get_editable_batch(db, user, batch_id)
    officer = find_user_by_identifier(db, payload.officer_identifier)
    if not officer or officer.role != Role.OFFICER or not officer.is_active:
        raise not_found("Agricultural officer")
    exists = db.scalar(
        select(BatchShare).where(
            BatchShare.batch_id == batch.id, BatchShare.officer_id == officer.id
        )
    )
    if not exists:
        db.add(BatchShare(batch_id=batch.id, officer_id=officer.id, shared_by_id=user.id))
        audit.record(
            db,
            action="batch.share",
            entity_type="grain_batch",
            entity_id=batch.id,
            actor_id=user.id,
            request=request,
            details={"officer_id": str(officer.id)},
        )
        db.commit()
    return Message(message="Batch shared")


@router.delete("/{batch_id}/shares/{officer_id}", response_model=Message)
def unshare_batch(
    batch_id: uuid.UUID,
    officer_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    db: DbSession,
):
    batch = get_editable_batch(db, user, batch_id)
    share = db.scalar(
        select(BatchShare).where(
            BatchShare.batch_id == batch.id, BatchShare.officer_id == officer_id
        )
    )
    if not share:
        raise not_found("Share")
    db.delete(share)
    audit.record(
        db,
        action="batch.unshare",
        entity_type="grain_batch",
        entity_id=batch.id,
        actor_id=user.id,
        request=request,
        details={"officer_id": str(officer_id)},
    )
    db.commit()
    return Message(message="Sharing removed")


# ------------------------------------------------------------------ inspections


@router.get("/{batch_id}/inspections", response_model=list[InspectionOut])
def list_inspections(batch_id: uuid.UUID, user: CurrentUser, db: DbSession):
    batch = get_visible_batch(db, user, batch_id)
    rows = db.scalars(
        select(Inspection)
        .where(Inspection.batch_id == batch.id)
        .order_by(Inspection.created_at.desc())
    ).all()
    return [
        InspectionOut.model_validate(r).model_copy(
            update={"author_name": r.author.full_name if r.author else None}
        )
        for r in rows
    ]


@router.post("/{batch_id}/inspections", response_model=InspectionOut, status_code=201)
def add_inspection(
    batch_id: uuid.UUID,
    payload: InspectionIn,
    request: Request,
    user: CurrentUser,
    db: DbSession,
):
    if user.role not in (Role.OFFICER, Role.ADMIN):
        raise forbidden("Only agricultural officers can add inspection notes")
    batch = get_visible_batch(db, user, batch_id)
    row = Inspection(batch_id=batch.id, author_id=user.id, **payload.model_dump())
    db.add(row)
    audit.record(
        db,
        action="inspection.create",
        entity_type="grain_batch",
        entity_id=batch.id,
        actor_id=user.id,
        request=request,
    )
    db.commit()
    return InspectionOut.model_validate(row).model_copy(update={"author_name": user.full_name})
