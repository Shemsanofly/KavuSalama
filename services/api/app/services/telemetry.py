"""Measurement ingestion: one code path for devices, Huawei IoTDA, the simulator and manual
entries. Transport adapters (HTTP device API, IoTDA push) only normalise payloads into an
`Observation`; all business rules live here."""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, conflict
from app.core.logging import get_logger
from app.models import Device, DeviceAssignment, GrainBatch, Measurement, User
from app.models.enums import BatchStatus, MeasurementSource, MoistureMethod
from app.rules import engine
from app.schemas.measurement import IngestResultOut, RuleResultOut
from app.services import alerts as alert_service
from app.services.criteria import get_engine_criteria

log = get_logger(__name__)

MAX_BACKFILL = timedelta(days=90)


@dataclass
class Observation:
    event_id: str
    measured_at: datetime
    grain_moisture_pct: Decimal | None = None
    temperature_c: Decimal | None = None
    relative_humidity_pct: Decimal | None = None
    moisture_method: MoistureMethod | None = None
    battery_pct: int | None = None
    rssi_dbm: int | None = None
    firmware_version: str | None = None
    simulated: bool = False
    note: str | None = None
    samples: list[Decimal] | None = None
    raw: dict | None = field(default=None)


def _assessment_summary(samples: list[Decimal] | None) -> dict | None:
    if not samples:
        return None
    lo, hi = min(samples), max(samples)
    mean = (sum(samples) / len(samples)).quantize(Decimal("0.01"))
    return {"count": len(samples), "mean": mean, "min": lo, "max": hi, "spread": hi - lo}


def _check_timestamp(measured_at: datetime, now: datetime) -> None:
    settings = get_settings()
    if measured_at > now + timedelta(minutes=settings.clock_skew_tolerance_minutes):
        raise AppError(422, "measured_at_in_future", "Measurement timestamp is in the future")
    if measured_at < now - MAX_BACKFILL:
        raise AppError(422, "measured_at_too_old", "Measurement is older than 90 days")


def _has_value(obs: Observation) -> bool:
    return any(
        v is not None
        for v in (obs.grain_moisture_pct, obs.temperature_c, obs.relative_humidity_pct)
    )


def _duplicate_result(existing: Measurement) -> IngestResultOut:
    return IngestResultOut(
        status="duplicate",
        measurement_id=existing.id,
        batch_id=existing.batch_id,
        quality_status=existing.quality_status,
        is_simulated=existing.is_simulated,
    )


def _to_reading(m: Measurement) -> engine.Reading:
    return engine.Reading(
        measured_at=m.measured_at,
        grain_moisture_pct=m.grain_moisture_pct,
        temperature_c=m.temperature_c,
        relative_humidity_pct=m.relative_humidity_pct,
        quality_status=m.quality_status,
    )


def _store_and_evaluate(
    db: Session,
    *,
    batch: GrainBatch,
    device: Device | None,
    obs: Observation,
    source: MeasurementSource,
    is_simulated: bool,
    recorded_by: User | None,
) -> IngestResultOut:
    now = datetime.now(UTC)
    _check_timestamp(obs.measured_at, now)
    if not _has_value(obs):
        raise AppError(422, "no_values", "At least one measurement value is required")
    if batch.status == BatchStatus.CLOSED:
        raise conflict("batch_closed", "The batch is closed and no longer accepts measurements")

    existing = db.scalar(select(Measurement).where(Measurement.event_id == obs.event_id))
    if existing:
        same_origin = (existing.device_id == (device.id if device else None)) and (
            existing.batch_id == batch.id
        )
        if not same_origin:
            raise conflict("event_id_conflict", "event_id already used by another source")
        return _duplicate_result(existing)

    criteria = get_engine_criteria(db, str(batch.crop_type))
    quality = engine.assess_quality(
        criteria, obs.grain_moisture_pct, obs.temperature_c, obs.relative_humidity_pct
    )
    moisture_method = obs.moisture_method
    if obs.grain_moisture_pct is None:
        moisture_method = None
    elif is_simulated:
        moisture_method = MoistureMethod.SIMULATED
    elif moisture_method is None:
        moisture_method = (
            MoistureMethod.MANUAL_ENTRY
            if source == MeasurementSource.MANUAL
            else MoistureMethod.DEVICE_PROBE
        )

    measurement = Measurement(
        id=uuid.uuid4(),
        event_id=obs.event_id,
        device_id=device.id if device else None,
        batch_id=batch.id,
        grain_moisture_pct=obs.grain_moisture_pct,
        temperature_c=obs.temperature_c,
        relative_humidity_pct=obs.relative_humidity_pct,
        source=source,
        moisture_method=moisture_method,
        quality_status=quality.status,
        quality_notes=quality.notes or None,
        measured_at=obs.measured_at,
        received_at=now,
        is_simulated=is_simulated,
        battery_pct=obs.battery_pct,
        recorded_by_id=recorded_by.id if recorded_by else None,
        note=obs.note,
        raw_payload=obs.raw,
    )
    try:
        with db.begin_nested():
            db.add(measurement)
    except IntegrityError:
        existing = db.scalar(select(Measurement).where(Measurement.event_id == obs.event_id))
        if existing:
            return _duplicate_result(existing)
        raise

    # ---- Rule evaluation -------------------------------------------------------------
    reading = _to_reading(measurement)
    newest_moisture_at = db.scalar(
        select(Measurement.measured_at)
        .where(
            Measurement.batch_id == batch.id,
            Measurement.grain_moisture_pct.is_not(None),
            Measurement.id != measurement.id,
        )
        .order_by(Measurement.measured_at.desc())
        .limit(1)
    )
    newest_any_at = db.scalar(
        select(Measurement.measured_at)
        .where(Measurement.batch_id == batch.id, Measurement.id != measurement.id)
        .order_by(Measurement.measured_at.desc())
        .limit(1)
    )
    is_newest = newest_any_at is None or obs.measured_at >= newest_any_at
    is_newest_moisture = newest_moisture_at is None or obs.measured_at >= newest_moisture_at

    window_end = max(obs.measured_at, newest_any_at or obs.measured_at)
    window = timedelta(hours=float(criteria.humidity_exposure_hours)) + timedelta(hours=2)
    recent = [
        _to_reading(m)
        for m in db.scalars(
            select(Measurement).where(
                Measurement.batch_id == batch.id,
                Measurement.measured_at >= window_end - window,
                Measurement.measured_at <= window_end,
            )
        ).all()
    ]

    results: list[engine.RuleResult] = []
    if is_newest_moisture and obs.grain_moisture_pct is not None:
        moisture = engine.evaluate_moisture(
            criteria, obs.grain_moisture_pct, quality.moisture_plausible
        )
        if moisture:
            results.append(moisture)
    env_quality = engine.evaluate_environment_quality(quality.notes)
    if env_quality:
        results.append(env_quality)
    if is_newest:
        temp = engine.evaluate_temperature(criteria, reading)
        if temp:
            results.append(temp)
    humidity = engine.evaluate_humidity_exposure(criteria, recent)
    if humidity:
        results.append(humidity)
    spread = (
        engine.evaluate_sample_spread(criteria, obs.samples)
        if obs.samples and is_newest_moisture
        else None
    )
    if spread:
        results.append(spread)

    raised: list[uuid.UUID] = []
    device_id = device.id if device else None
    for result in results:
        if result.raises_alert:
            alert = alert_service.raise_alert(
                db,
                result,
                owner_id=batch.owner_id,
                batch_id=batch.id,
                device_id=device_id,
                measurement_id=measurement.id,
                is_simulated=is_simulated,
                now=now,
            )
            raised.append(alert.id)
        cleared = alert_service.CLEARS.get(result.rule_code, ())
        alert_service.clear_conditions(db, cleared, batch_id=batch.id, device_id=device_id)

    to_clear: list[str] = []
    if obs.samples and is_newest_moisture and spread is None:
        to_clear.append("MOISTURE_UNEVEN")  # a new multi-sample assessment came out even
    if is_newest:
        to_clear.append("DATA_STALE")
        env_ok = quality.environment_plausible
        if humidity is None and reading.relative_humidity_pct is not None and env_ok:
            to_clear.append("HUMIDITY_PROLONGED")
        if (
            reading.temperature_c is not None
            and quality.environment_plausible
            and not any(r.rule_code == "TEMPERATURE_ABOVE_CRITERION" for r in results)
        ):
            to_clear.append("TEMPERATURE_ABOVE_CRITERION")
        if env_quality is None and (
            reading.temperature_c is not None or reading.relative_humidity_pct is not None
        ):
            to_clear.append("SENSOR_READING_INVALID")
    alert_service.clear_conditions(db, to_clear, batch_id=batch.id, device_id=device_id)

    log.info(
        "measurement_stored",
        measurement_id=str(measurement.id),
        batch_id=str(batch.id),
        source=source.value,
        simulated=is_simulated,
        quality=quality.status.value,
        rules=[r.rule_code for r in results],
    )
    return IngestResultOut(
        status="stored",
        measurement_id=measurement.id,
        batch_id=batch.id,
        quality_status=quality.status,
        is_simulated=is_simulated,
        evaluations=[RuleResultOut(**r.to_dict()) for r in results],
        alerts_raised=raised,
        assessment=_assessment_summary(obs.samples),
    )


def touch_device(device: Device, obs: Observation, now: datetime | None = None) -> None:
    device.last_seen_at = now or datetime.now(UTC)
    device.offline_alerted_at = None
    if obs.battery_pct is not None:
        device.last_battery_pct = obs.battery_pct
    if obs.rssi_dbm is not None:
        device.last_rssi_dbm = obs.rssi_dbm
    if obs.firmware_version:
        device.firmware_version = obs.firmware_version


def ingest_device_observation(
    db: Session, device: Device, obs: Observation, source: MeasurementSource
) -> IngestResultOut:
    """Process telemetry from an authenticated device. Commits the transaction."""
    settings = get_settings()
    if device.is_simulator and not settings.allow_simulated_devices:
        raise AppError(403, "simulator_disabled", "Simulated devices are disabled")
    is_simulated = device.is_simulator or obs.simulated
    if device.is_simulator:
        source = MeasurementSource.SIMULATOR

    # Heartbeat is recorded even if the measurement is later rejected.
    touch_device(device, obs)
    alert_service.clear_conditions(db, ["DEVICE_OFFLINE"], batch_id=None, device_id=device.id)

    # Replays of an already stored event are acknowledged even if the device has since
    # been reassigned, so offline devices can safely resend their queue.
    existing = db.scalar(select(Measurement).where(Measurement.event_id == obs.event_id))
    if existing is not None and existing.device_id == device.id:
        db.commit()
        return _duplicate_result(existing)

    active = db.scalar(
        select(DeviceAssignment).where(
            DeviceAssignment.device_id == device.id, DeviceAssignment.unassigned_at.is_(None)
        )
    )
    if active is None:
        db.commit()
        raise conflict(
            "no_active_assignment",
            "Device is not assigned to a grain batch; measurement not stored",
        )
    if obs.measured_at < active.assigned_at - timedelta(
        minutes=settings.clock_skew_tolerance_minutes
    ):
        db.commit()
        raise conflict(
            "measured_before_assignment",
            "Measurement predates the device's current batch assignment; not stored",
        )
    batch = db.get(GrainBatch, active.batch_id)
    assert batch is not None
    try:
        result = _store_and_evaluate(
            db,
            batch=batch,
            device=device,
            obs=obs,
            source=source,
            is_simulated=is_simulated,
            recorded_by=None,
        )
    except AppError:
        db.commit()  # keep the heartbeat
        raise
    db.commit()
    return result


def record_manual_measurement(
    db: Session, user: User, batch: GrainBatch, obs: Observation
) -> IngestResultOut:
    result = _store_and_evaluate(
        db,
        batch=batch,
        device=None,
        obs=obs,
        source=MeasurementSource.MANUAL,
        is_simulated=False,
        recorded_by=user,
    )
    db.commit()
    return result
