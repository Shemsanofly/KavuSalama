"""Grain batch business logic and monitoring summaries."""

import secrets
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import bad_request
from app.models import Alert, Device, DeviceAssignment, GrainBatch, Measurement, User
from app.models.enums import AlertSeverity, AlertStatus, BatchStatus, QualityStatus
from app.rules import engine
from app.schemas.batch import BatchOut, DeviceBrief, LatestReadings
from app.services.criteria import get_engine_criteria

ALLOWED_TRANSITIONS: dict[BatchStatus, set[BatchStatus]] = {
    BatchStatus.REGISTERED: {BatchStatus.DRYING, BatchStatus.CLOSED},
    BatchStatus.DRYING: {BatchStatus.READY_FOR_REVIEW, BatchStatus.CLOSED},
    BatchStatus.READY_FOR_REVIEW: {BatchStatus.DRYING, BatchStatus.STORED, BatchStatus.CLOSED},
    BatchStatus.STORED: {BatchStatus.DRYING, BatchStatus.CLOSED},
    BatchStatus.CLOSED: set(),
}

CROP_PREFIX = {"MAIZE": "MZ"}


def generate_batch_code(db: Session, crop_type: str) -> str:
    prefix = CROP_PREFIX.get(crop_type, "GR")
    for _ in range(10):
        code = f"{prefix}-{datetime.now(UTC):%y%m}-{secrets.token_hex(3).upper()}"
        if not db.scalar(select(GrainBatch.id).where(GrainBatch.batch_code == code)):
            return code
    raise RuntimeError("Could not generate a unique batch code")


def change_status(batch: GrainBatch, new_status: BatchStatus) -> None:
    if new_status == batch.status:
        return
    if new_status not in ALLOWED_TRANSITIONS[batch.status]:
        raise bad_request(
            "invalid_status_transition",
            f"Cannot change batch status from {batch.status} to {new_status}",
            {"allowed": sorted(ALLOWED_TRANSITIONS[batch.status])},
        )
    batch.status = new_status
    batch.status_changed_at = datetime.now(UTC)


def device_connection_status(device: Device | None, now: datetime | None = None) -> str:
    if device is None:
        return "NONE"
    if not device.is_active:
        return "INACTIVE"
    if device.last_seen_at is None:
        return "NEVER_CONNECTED"
    now = now or datetime.now(UTC)
    limit = timedelta(minutes=get_settings().device_offline_minutes)
    return "ONLINE" if now - device.last_seen_at < limit else "OFFLINE"


def active_assignment_for_batch(db: Session, batch_id: uuid.UUID) -> DeviceAssignment | None:
    return db.scalar(
        select(DeviceAssignment).where(
            DeviceAssignment.batch_id == batch_id, DeviceAssignment.unassigned_at.is_(None)
        )
    )


def _latest_by_batch(db: Session, batch_ids: Sequence[uuid.UUID], condition) -> dict:
    if not batch_ids:
        return {}
    rows = db.scalars(
        select(Measurement)
        .where(Measurement.batch_id.in_(batch_ids), condition)
        .distinct(Measurement.batch_id)
        .order_by(Measurement.batch_id, Measurement.measured_at.desc())
    ).all()
    return {m.batch_id: m for m in rows}


def build_summaries(db: Session, batches: Sequence[GrainBatch]) -> list[BatchOut]:
    """Attach device, latest readings, open alerts and an overall monitoring status."""
    ids = [b.id for b in batches]
    now = datetime.now(UTC)
    moisture = _latest_by_batch(
        db,
        ids,
        and_(
            Measurement.grain_moisture_pct.is_not(None),
            Measurement.quality_status != QualityStatus.INVALID,
        ),
    )
    environment = _latest_by_batch(
        db,
        ids,
        and_(
            (Measurement.temperature_c.is_not(None))
            | (Measurement.relative_humidity_pct.is_not(None)),
            Measurement.quality_status != QualityStatus.INVALID,
        ),
    )
    last_received = (
        dict(
            db.execute(
                select(Measurement.batch_id, func.max(Measurement.measured_at))
                .where(Measurement.batch_id.in_(ids))
                .group_by(Measurement.batch_id)
            ).all()
        )
        if ids
        else {}
    )
    open_alerts: dict[uuid.UUID, list[tuple]] = {}
    if ids:
        for batch_id, rule_code, severity in db.execute(
            select(Alert.batch_id, Alert.rule_code, Alert.severity).where(
                Alert.batch_id.in_(ids), Alert.status != AlertStatus.RESOLVED
            )
        ).all():
            open_alerts.setdefault(batch_id, []).append((rule_code, severity))
    assignments = (
        {
            a.batch_id: a
            for a in db.scalars(
                select(DeviceAssignment).where(
                    DeviceAssignment.batch_id.in_(ids), DeviceAssignment.unassigned_at.is_(None)
                )
            ).all()
        }
        if ids
        else {}
    )
    owners = (
        {
            u.id: u.full_name
            for u in db.scalars(
                select(User).where(User.id.in_({b.owner_id for b in batches}))
            ).all()
        }
        if ids
        else {}
    )
    criteria_cache: dict[str, engine.Criteria] = {}

    out: list[BatchOut] = []
    for b in batches:
        assignment = assignments.get(b.id)
        device = db.get(Device, assignment.device_id) if assignment else None
        conn = device_connection_status(device, now)
        m = moisture.get(b.id)
        e = environment.get(b.id)
        latest = LatestReadings(
            grain_moisture_pct=m.grain_moisture_pct if m else None,
            grain_moisture_measured_at=m.measured_at if m else None,
            grain_moisture_source=m.source if m else None,
            grain_moisture_method=m.moisture_method if m else None,
            grain_moisture_is_simulated=m.is_simulated if m else False,
            temperature_c=e.temperature_c if e else None,
            relative_humidity_pct=e.relative_humidity_pct if e else None,
            environment_measured_at=e.measured_at if e else None,
            environment_is_simulated=e.is_simulated if e else False,
            last_received_at=last_received.get(b.id),
        )
        alerts = open_alerts.get(b.id, [])
        monitoring_status = None
        if b.status != BatchStatus.CLOSED:
            crop = str(b.crop_type)
            if crop not in criteria_cache:
                criteria_cache[crop] = get_engine_criteria(db, crop)
            crit = criteria_cache[crop]
            moisture_eval = (
                engine.evaluate_moisture(
                    crit, m.grain_moisture_pct, m.quality_status == QualityStatus.VALID
                )
                if m
                else None
            )
            stale = (
                latest.last_received_at is not None
                and now - latest.last_received_at >= timedelta(minutes=crit.stale_after_minutes)
            )
            monitoring_status = engine.overall_batch_status(
                has_assigned_device=device is not None,
                device_offline=conn == "OFFLINE",
                latest_moisture_status=moisture_eval.status if moisture_eval else None,
                has_open_warnings=any(
                    sev in (AlertSeverity.WARNING, AlertSeverity.CRITICAL)
                    and code != "MOISTURE_ABOVE_CRITERION"
                    for code, sev in alerts
                ),
                data_stale=stale,
            ).value
        out.append(
            BatchOut.model_validate(b).model_copy(
                update={
                    "owner_name": owners.get(b.owner_id),
                    "device": (
                        DeviceBrief.model_validate(device).model_copy(
                            update={"connection_status": conn}
                        )
                        if device
                        else None
                    ),
                    "latest": latest,
                    "open_alert_count": len(alerts),
                    "monitoring_status": monitoring_status,
                }
            )
        )
    return out
