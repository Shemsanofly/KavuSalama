"""Periodic checks that cannot be triggered by an incoming measurement:
device disconnection and stale measurement data."""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.models import Alert, Device, DeviceAssignment, GrainBatch, Measurement
from app.models.enums import AlertStatus, BatchStatus
from app.rules import engine
from app.services import alerts as alert_service
from app.services import notifications
from app.services.criteria import get_engine_criteria

log = get_logger(__name__)
ADVISORY_LOCK_ID = 7_314_159  # arbitrary, constant


def run_checks(db: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    settings = get_settings()
    got_lock = db.scalar(text("SELECT pg_try_advisory_xact_lock(:id)"), {"id": ADVISORY_LOCK_ID})
    if not got_lock:
        return {"skipped": True}

    offline_count = 0
    cutoff = now - timedelta(minutes=settings.device_offline_minutes)
    devices = db.scalars(
        select(Device).where(
            Device.is_active.is_(True),
            Device.last_seen_at.is_not(None),
            Device.last_seen_at < cutoff,
            Device.offline_alerted_at.is_(None),
        )
    ).all()
    for device in devices:
        result = engine.evaluate_device_offline(
            device.device_code, device.last_seen_at, now, settings.device_offline_minutes
        )
        if not result:
            continue
        assignment = db.scalar(
            select(DeviceAssignment).where(
                DeviceAssignment.device_id == device.id, DeviceAssignment.unassigned_at.is_(None)
            )
        )
        batch = db.get(GrainBatch, assignment.batch_id) if assignment else None
        alert_service.raise_alert(
            db,
            result,
            owner_id=batch.owner_id if batch else device.owner_id,
            batch_id=batch.id if batch else None,
            device_id=device.id,
            is_simulated=device.is_simulator,
            now=now,
        )
        device.offline_alerted_at = now
        offline_count += 1

    stale_count = 0
    last_by_batch = db.execute(
        select(
            GrainBatch,
            func.max(Measurement.measured_at),
            func.bool_and(Measurement.is_simulated),
        )
        .join(Measurement, Measurement.batch_id == GrainBatch.id)
        .where(GrainBatch.status != BatchStatus.CLOSED)
        .group_by(GrainBatch.id)
    ).all()
    for batch, last_at, all_simulated in last_by_batch:
        criteria = get_engine_criteria(db, str(batch.crop_type))
        result = engine.evaluate_staleness(criteria, last_at, now)
        if not result:
            continue
        already = db.scalar(
            select(Alert.id).where(
                Alert.dedup_key == alert_service.dedup_key("DATA_STALE", batch.id, None),
                Alert.status != AlertStatus.RESOLVED,
                Alert.condition_cleared_at.is_(None),
            )
        )
        if already:
            continue
        alert_service.raise_alert(
            db,
            result,
            owner_id=batch.owner_id,
            batch_id=batch.id,
            device_id=None,
            is_simulated=bool(all_simulated),
            now=now,
        )
        stale_count += 1

    db.commit()
    summary = {"skipped": False, "devices_offline": offline_count, "batches_stale": stale_count}
    if offline_count or stale_count:
        log.info("monitor_checks", **summary)
    return summary


def run_once() -> dict:
    with SessionLocal() as db:
        summary = run_checks(db)
        if notifications.sms_available():
            summary["sms"] = notifications.dispatch_pending(db)
        return summary


async def monitor_loop(stop: asyncio.Event) -> None:
    interval = get_settings().monitor_interval_seconds
    while not stop.is_set():
        try:
            await asyncio.to_thread(run_once)
        except Exception:  # noqa: BLE001 - keep the loop alive, log the failure
            log.exception("monitor_checks_failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except TimeoutError:
            pass
