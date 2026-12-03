"""Authenticated telemetry ingestion interfaces (never public / anonymous)."""

import json
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Request, Response, status
from pydantic import ValidationError
from sqlalchemy import select

from app.api.deps import AuthenticatedDevice, DbSession
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.rate_limit import enforce, limiter
from app.integrations.huawei_iotda import adapter as iotda
from app.models import Device
from app.models.enums import MeasurementSource
from app.schemas.measurement import IngestResultOut, TelemetryIn
from app.services import alerts as alert_service
from app.services import notifications, telemetry
from app.services.indicator import DeviceIndicatorOut, compute_indicator

router = APIRouter(tags=["telemetry"])
log = get_logger(__name__)


@router.post(
    "/telemetry/measurements",
    response_model=IngestResultOut,
    status_code=status.HTTP_201_CREATED,
    summary="Direct device ingestion (HTTPS + per-device X-Device-Key)",
)
def ingest(
    payload: TelemetryIn,
    device: AuthenticatedDevice,
    response: Response,
    db: DbSession,
    background: BackgroundTasks,
):
    s = get_settings()
    if not limiter.hit(f"telemetry:{device.id}", s.rate_limit_telemetry_per_minute):
        raise AppError(429, "rate_limited", "Too many measurements from this device")
    if payload.device_id != device.device_code:
        raise AppError(403, "device_mismatch", "Payload device_id does not match credentials")
    obs = telemetry.Observation(
        event_id=payload.event_id,
        measured_at=payload.measured_at,
        grain_moisture_pct=payload.grain_moisture_pct,
        temperature_c=payload.temperature_c,
        relative_humidity_pct=payload.relative_humidity_pct,
        moisture_method=payload.moisture_source,
        battery_pct=payload.battery_pct,
        rssi_dbm=payload.rssi_dbm,
        firmware_version=payload.firmware_version,
        simulated=payload.simulated,
        raw=json.loads(payload.model_dump_json()),
    )
    result = telemetry.ingest_device_observation(db, device, obs, MeasurementSource.DEVICE)
    if result.alerts_raised:
        background.add_task(notifications.dispatch_in_background)
    if result.status == "duplicate":
        response.status_code = status.HTTP_200_OK
    return result


@router.get(
    "/telemetry/device-status",
    response_model=DeviceIndicatorOut,
    summary="Device fetches its LED / buzzer / OLED state (X-Device-Key)",
)
def device_status(device: AuthenticatedDevice, db: DbSession):
    """Cloud-to-device feedback: lets a manual meter reading or an alert entered in the app
    light the device's LEDs, and lets acknowledging the alert in the app silence the buzzer.
    Polling also counts as a heartbeat for connection status."""
    s = get_settings()
    if not limiter.hit(f"device-status:{device.id}", s.rate_limit_telemetry_per_minute):
        raise AppError(429, "rate_limited", "Too many status requests from this device")
    device.last_seen_at = datetime.now(UTC)
    device.offline_alerted_at = None
    alert_service.clear_conditions(db, ["DEVICE_OFFLINE"], batch_id=None, device_id=device.id)
    out = compute_indicator(db, device)
    db.commit()
    return out


@router.post(
    "/integrations/huawei-iotda/push",
    summary="Huawei IoTDA data forwarding target (device.property / report)",
)
async def iotda_push(request: Request, db: DbSession, background: BackgroundTasks):
    """Receives IoTDA HTTP(S) push messages.

    Authentication failures return 401. Messages that are authentic but cannot be stored
    (unknown device, no batch assignment, invalid values) are acknowledged with 200 and an
    explicit `rejected` outcome: IoTDA discards failed pushes and blocklists targets after
    repeated failures, so business rejections must not look like transport failures.
    """
    s = get_settings()
    if not s.iotda_enabled:
        raise AppError(404, "not_found", "IoTDA integration is not enabled")
    enforce(request, "iotda", max(s.rate_limit_telemetry_per_minute * 10, 600))
    try:
        iotda.verify_signature(
            s.iotda_push_token, dict(request.headers), s.iotda_signature_max_age_seconds
        )
    except iotda.IoTDAAuthError as exc:
        log.warning("iotda_auth_failed", reason=str(exc))
        raise AppError(401, "iotda_not_authenticated", "Invalid IoTDA signature") from exc

    try:
        body = json.loads(await request.body())
        parsed = iotda.parse_property_report(body, s.iotda_service_id)
    except (ValueError, iotda.IoTDAPayloadError) as exc:
        log.warning("iotda_payload_rejected", reason=str(exc))
        return {"outcome": "rejected", "reason": "invalid_payload"}

    device = db.scalar(select(Device).where(Device.iotda_device_id == parsed.iotda_device_id))
    if not device or not device.is_active:
        log.warning("iotda_unknown_device", iotda_device_id=parsed.iotda_device_id)
        return {"outcome": "rejected", "reason": "unknown_device"}

    results = []
    for obs in parsed.observations:
        try:
            # Re-validate value ranges with the same schema as direct ingestion.
            TelemetryIn(
                event_id=obs.event_id,
                device_id=device.device_code,
                measured_at=obs.measured_at,
                temperature_c=obs.temperature_c,
                relative_humidity_pct=obs.relative_humidity_pct,
                grain_moisture_pct=obs.grain_moisture_pct,
                battery_pct=obs.battery_pct,
            )
            r = telemetry.ingest_device_observation(db, device, obs, MeasurementSource.IOTDA)
            if r.alerts_raised:
                background.add_task(notifications.dispatch_in_background)
            results.append({"event_id": obs.event_id, "outcome": r.status})
        except ValidationError:
            results.append(
                {"event_id": obs.event_id, "outcome": "rejected", "reason": "invalid_values"}
            )
        except AppError as exc:
            results.append({"event_id": obs.event_id, "outcome": "rejected", "reason": exc.code})
    return {"outcome": "processed", "results": results}
