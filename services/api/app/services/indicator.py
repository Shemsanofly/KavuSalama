"""What the monitoring device should show locally (design document §4-§7).

The ESP32 node has green / yellow / red LEDs, a buzzer and a 0.96" OLED. The cloud decides the
state from the batch's evaluated status and open alerts, so a manual meter reading entered in
the app (e.g. 16 % maize) lights the red LED on the device, and acknowledging the alert in the
app silences the buzzer.

  red    moisture above the criterion / uneven drying, or any CRITICAL open alert
         (alerts whose condition has already cleared no longer count)
  yellow other open warnings, inspection required, or no grain moisture measured yet
  green  moisture criterion met and no open warnings (other storage checks still apply)
  off    device not assigned to a batch
  buzzer only while a red-level alert is still OPEN (not yet acknowledged)
"""

from datetime import UTC, datetime

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Alert, Device, DeviceAssignment, GrainBatch, User
from app.models.enums import AlertSeverity, AlertStatus, Language
from app.rules.engine import DEFAULT_MAX_GAP
from app.services.batches import build_summaries
from app.services.criteria import get_engine_criteria

RED_RULES = {"MOISTURE_ABOVE_CRITERION", "MOISTURE_UNEVEN", "MOISTURE_INVALID"}
OLED_WIDTH = 21  # characters per line, 128 px wide with the default 6x8 font

STATUS_TEXT = {
    "sw": {
        "PROCEED_WITH_CHECKS": "Kigezo kimefikiwa",
        "CONTINUE_DRYING": "ENDELEA KUKAUSHA",
        "INSPECTION_REQUIRED": "Kagua ghala",
        "MEASUREMENT_UNAVAILABLE": "Pima unyevu",
        "DEVICE_OFFLINE": "Kifaa nje ya mtandao",
        None: "Hakuna kundi",
    },
    "en": {
        "PROCEED_WITH_CHECKS": "Criterion met",
        "CONTINUE_DRYING": "CONTINUE DRYING",
        "INSPECTION_REQUIRED": "Inspect store",
        "MEASUREMENT_UNAVAILABLE": "Measure moisture",
        "DEVICE_OFFLINE": "Device offline",
        None: "Not assigned",
    },
}
MOISTURE_LABEL = {"sw": "Unyevu", "en": "Grain"}
ALERTS_LABEL = {"sw": "Tahadhari", "en": "Alerts"}


class LocalRules(BaseModel):
    """Limits the device keeps (in flash) to warn on its own while it cannot reach the cloud.
    Same values and gap rule as the server's HUMIDITY_PROLONGED / TEMPERATURE rules."""

    humidity_warning_pct: float
    humidity_exposure_hours: float
    max_storage_temp_c: float | None
    gap_break_minutes: int
    criteria_version: int


class DeviceIndicatorOut(BaseModel):
    device_code: str
    batch_id: str | None
    batch_code: str | None
    indicator: str  # green | yellow | red | off
    buzzer: bool
    monitoring_status: str | None
    open_alerts: int
    unacknowledged_alerts: int
    display_lines: list[str]
    language: str
    latest_moisture_pct: float | None
    poll_interval_s: int
    server_time: datetime
    local_rules: LocalRules | None = None


def _ascii(text: str) -> str:
    return text.encode("ascii", "ignore").decode()[:OLED_WIDTH]


def compute_indicator(db: Session, device: Device) -> DeviceIndicatorOut:
    settings = get_settings()
    assignment = db.scalar(
        select(DeviceAssignment).where(
            DeviceAssignment.device_id == device.id, DeviceAssignment.unassigned_at.is_(None)
        )
    )
    batch = db.get(GrainBatch, assignment.batch_id) if assignment else None
    owner = (
        db.get(User, batch.owner_id)
        if batch
        else (db.get(User, device.owner_id) if device.owner_id else None)
    )
    lang = owner.preferred_language.value if owner else Language.SW.value
    now = datetime.now(UTC)
    if batch is None:
        return DeviceIndicatorOut(
            device_code=device.device_code,
            batch_id=None,
            batch_code=None,
            indicator="off",
            buzzer=False,
            monitoring_status=None,
            open_alerts=0,
            unacknowledged_alerts=0,
            display_lines=[_ascii(device.device_code), "", _ascii(STATUS_TEXT[lang][None])],
            language=lang,
            latest_moisture_pct=None,
            poll_interval_s=settings.device_status_poll_seconds,
            server_time=now,
        )

    summary = build_summaries(db, [batch])[0]
    criteria = get_engine_criteria(db, str(batch.crop_type))
    local_rules = LocalRules(
        humidity_warning_pct=float(criteria.humidity_warning_pct),
        humidity_exposure_hours=float(criteria.humidity_exposure_hours),
        max_storage_temp_c=(
            float(criteria.max_storage_temp_c) if criteria.max_storage_temp_c is not None else None
        ),
        gap_break_minutes=int(DEFAULT_MAX_GAP.total_seconds() // 60),
        criteria_version=criteria.version,
    )
    alerts = db.scalars(
        select(Alert).where(Alert.batch_id == batch.id, Alert.status != AlertStatus.RESOLVED)
    ).all()
    # Only conditions that are still present drive the LEDs; a cleared condition waits for the
    # farmer to resolve it in the app but no longer keeps the device red.
    active = [a for a in alerts if a.condition_cleared_at is None]
    warnings = [a for a in active if a.severity in (AlertSeverity.WARNING, AlertSeverity.CRITICAL)]
    red_alerts = [
        a for a in warnings if a.severity == AlertSeverity.CRITICAL or a.rule_code in RED_RULES
    ]
    status = summary.monitoring_status
    if red_alerts or status == "CONTINUE_DRYING":
        indicator = "red"
    elif warnings or status in ("INSPECTION_REQUIRED", "MEASUREMENT_UNAVAILABLE", None):
        indicator = "yellow"
    else:
        indicator = "green"
    unacked = [a for a in alerts if a.status == AlertStatus.OPEN]
    buzzer = indicator == "red" and any(a.status == AlertStatus.OPEN for a in red_alerts)

    moisture = summary.latest.grain_moisture_pct if summary.latest else None
    moisture_line = f"{MOISTURE_LABEL[lang]}: " + (f"{float(moisture):.1f}%" if moisture else "--")
    status_line = STATUS_TEXT[lang].get(status, STATUS_TEXT[lang]["INSPECTION_REQUIRED"])
    lines = [_ascii(batch.batch_code), _ascii(moisture_line), _ascii(status_line)]
    if warnings:
        lines.append(_ascii(f"{ALERTS_LABEL[lang]}: {len(warnings)}"))
    return DeviceIndicatorOut(
        device_code=device.device_code,
        batch_id=str(batch.id),
        batch_code=batch.batch_code,
        indicator=indicator,
        buzzer=buzzer,
        monitoring_status=status,
        open_alerts=len(alerts),
        unacknowledged_alerts=len(unacked),
        display_lines=lines,
        language=lang,
        latest_moisture_pct=float(moisture) if moisture is not None else None,
        poll_interval_s=settings.device_status_poll_seconds,
        server_time=now,
        local_rules=local_rules,
    )
