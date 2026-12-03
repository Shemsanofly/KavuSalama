import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request
from sqlalchemy import case, func, select

from app.api.deps import CurrentUser, DbSession
from app.core.errors import forbidden, not_found
from app.models import Alert, Device, GrainBatch, Measurement, Notification
from app.models.enums import AlertSeverity, AlertStatus, Role
from app.repositories.access import visible_alerts
from app.schemas.common import Page
from app.schemas.measurement import MeasurementOut
from app.schemas.other import (
    AlertActionIn,
    AlertActionOut,
    AlertDetailOut,
    AlertNoteIn,
    AlertOut,
)
from app.services import alerts as alert_service
from app.services import audit

router = APIRouter(prefix="/alerts", tags=["alerts"])

SEVERITY_ORDER = case(
    (Alert.severity == AlertSeverity.CRITICAL, 0),
    (Alert.severity == AlertSeverity.WARNING, 1),
    else_=2,
)


def _enrich(db, alerts: list[Alert]) -> list[AlertOut]:
    batch_ids = {a.batch_id for a in alerts if a.batch_id}
    device_ids = {a.device_id for a in alerts if a.device_id}
    batch_codes = (
        dict(
            db.execute(
                select(GrainBatch.id, GrainBatch.batch_code).where(GrainBatch.id.in_(batch_ids))
            ).all()
        )
        if batch_ids
        else {}
    )
    device_codes = (
        dict(
            db.execute(select(Device.id, Device.device_code).where(Device.id.in_(device_ids))).all()
        )
        if device_ids
        else {}
    )
    return [
        AlertOut.model_validate(a).model_copy(
            update={
                "batch_code": batch_codes.get(a.batch_id),
                "device_code": device_codes.get(a.device_id),
            }
        )
        for a in alerts
    ]


def _get_alert(db, user, alert_id: uuid.UUID) -> Alert:
    alert = db.scalar(visible_alerts(user).where(Alert.id == alert_id))
    if not alert:
        raise not_found("Alert")
    return alert


def _client(payload) -> alert_service.ClientAction:
    if payload is None:
        return alert_service.NO_CLIENT
    return alert_service.ClientAction(payload.client_action_id, payload.client_recorded_at)


def _require_owner_or_admin(user, alert: Alert) -> None:
    if user.role == Role.ADMIN:
        return
    if user.role == Role.FARMER and alert.owner_id == user.id:
        return
    raise forbidden("Only the batch owner can acknowledge or resolve this alert")


@router.get("", response_model=Page[AlertOut])
def list_alerts(
    user: CurrentUser,
    db: DbSession,
    state: Annotated[str, Query(pattern="^(active|history|all)$")] = "active",
    severity: AlertSeverity | None = None,
    batch_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    q = visible_alerts(user)
    if state == "active":
        q = q.where(Alert.status != AlertStatus.RESOLVED)
    elif state == "history":
        q = q.where(Alert.status == AlertStatus.RESOLVED)
    if severity:
        q = q.where(Alert.severity == severity)
    if batch_id:
        q = q.where(Alert.batch_id == batch_id)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(
        q.order_by(SEVERITY_ORDER, Alert.last_triggered_at.desc()).limit(limit).offset(offset)
    ).all()
    return Page(items=_enrich(db, list(rows)), total=total or 0, limit=limit, offset=offset)


@router.get("/{alert_id}", response_model=AlertDetailOut)
def get_alert(alert_id: uuid.UUID, user: CurrentUser, db: DbSession):
    alert = _get_alert(db, user, alert_id)
    base = _enrich(db, [alert])[0]
    measurement = (
        db.get(Measurement, alert.triggering_measurement_id)
        if alert.triggering_measurement_id
        else None
    )
    return AlertDetailOut(
        **base.model_dump(),
        actions=[
            AlertActionOut.model_validate(a).model_copy(
                update={"user_name": a.user.full_name if a.user else None}
            )
            for a in alert.actions
        ],
        notifications=db.scalars(
            select(Notification)
            .where(Notification.alert_id == alert.id)
            .order_by(Notification.created_at)
        ).all(),
        triggering_measurement=(
            MeasurementOut.model_validate(measurement).model_dump(mode="json")
            if measurement
            else None
        ),
    )


@router.patch("/{alert_id}/acknowledge", response_model=AlertDetailOut)
def acknowledge_alert(
    alert_id: uuid.UUID, user: CurrentUser, db: DbSession, payload: AlertActionIn | None = None
):
    alert = _get_alert(db, user, alert_id)
    _require_owner_or_admin(user, alert)
    alert_service.acknowledge(db, alert, user, payload.note if payload else None, _client(payload))
    db.commit()
    return get_alert(alert_id, user, db)


@router.patch("/{alert_id}/resolve", response_model=AlertDetailOut)
def resolve_alert(
    alert_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    payload: AlertActionIn | None = None,
):
    alert = _get_alert(db, user, alert_id)
    _require_owner_or_admin(user, alert)
    alert_service.resolve(db, alert, user, payload.note if payload else None, _client(payload))
    if user.role == Role.ADMIN and alert.owner_id != user.id:
        audit.record(
            db,
            action="alert.resolve_by_admin",
            entity_type="alert",
            entity_id=alert.id,
            actor_id=user.id,
            request=request,
        )
    db.commit()
    return get_alert(alert_id, user, db)


@router.post("/{alert_id}/actions", response_model=AlertDetailOut, status_code=201)
def add_alert_note(alert_id: uuid.UUID, payload: AlertNoteIn, user: CurrentUser, db: DbSession):
    """Record a corrective action or note (owner, admin, or an officer the batch is shared
    with)."""
    alert = _get_alert(db, user, alert_id)
    alert_service.add_note(
        db,
        alert,
        user,
        payload.note,
        corrective=payload.corrective_action and user.role != Role.OFFICER,
        client=_client(payload),
    )
    db.commit()
    return get_alert(alert_id, user, db)
