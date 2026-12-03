import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from app.models.enums import AlertActionType, AlertSeverity, AlertStatus, CropType
from app.schemas.common import ORMModel

# ---------------------------------------------------------------- Alerts


class AlertActionOut(ORMModel):
    id: uuid.UUID
    action_type: AlertActionType
    note: str | None
    user_id: uuid.UUID | None
    user_name: str | None = None
    created_at: datetime
    client_recorded_at: datetime | None = None


class AlertOut(ORMModel):
    id: uuid.UUID
    rule_code: str
    rule_version: str
    severity: AlertSeverity
    status: AlertStatus
    batch_id: uuid.UUID | None
    batch_code: str | None = None
    device_id: uuid.UUID | None
    device_code: str | None = None
    triggering_measurement_id: uuid.UUID | None
    triggering_condition: str
    title: dict[str, str]
    explanation: dict[str, str]
    recommended_action: dict[str, str]
    is_simulated: bool
    occurrence_count: int
    first_triggered_at: datetime
    last_triggered_at: datetime
    condition_cleared_at: datetime | None
    acknowledged_at: datetime | None
    resolved_at: datetime | None


class NotificationOut(ORMModel):
    channel: str
    status: str
    provider: str | None
    recipient_masked: str | None
    error: str | None
    created_at: datetime
    sent_at: datetime | None


class AlertDetailOut(AlertOut):
    actions: list[AlertActionOut] = []
    notifications: list[NotificationOut] = []
    triggering_measurement: dict | None = None


class OfflineActionFields(BaseModel):
    """Set by the phone when the action was recorded offline and is being synced later."""

    client_action_id: uuid.UUID | None = None
    client_recorded_at: datetime | None = None


class AlertActionIn(OfflineActionFields):
    note: str | None = Field(default=None, max_length=2000)


class AlertNoteIn(OfflineActionFields):
    note: str = Field(min_length=2, max_length=2000)
    corrective_action: bool = True


# ---------------------------------------------------------------- Devices


class DeviceCreateIn(BaseModel):
    device_code: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9_\-]+$")
    name: str = Field(min_length=2, max_length=120)
    iotda_device_id: str | None = Field(default=None, max_length=128)
    firmware_version: str | None = Field(default=None, max_length=40)
    is_simulator: bool = False
    supports_battery: bool = True
    owner_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=2000)


class DeviceUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    iotda_device_id: str | None = Field(default=None, max_length=128)
    is_active: bool | None = None
    owner_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=2000)


class DeviceAssignIn(BaseModel):
    batch_id: uuid.UUID | None = Field(
        default=None, description="Batch to assign; null ends the current assignment"
    )
    notes: str | None = Field(default=None, max_length=1000)


class DeviceOut(ORMModel):
    id: uuid.UUID
    device_code: str
    name: str
    iotda_device_id: str | None
    firmware_version: str | None
    is_simulator: bool
    is_active: bool
    supports_battery: bool
    api_key_prefix: str | None
    credentials_rotated_at: datetime | None
    owner_id: uuid.UUID | None
    owner_name: str | None = None
    last_seen_at: datetime | None
    last_battery_pct: int | None
    last_rssi_dbm: int | None
    connection_status: str = "UNKNOWN"
    assigned_batch_id: uuid.UUID | None = None
    assigned_batch_code: str | None = None
    notes: str | None
    created_at: datetime


class DeviceCredentialsOut(BaseModel):
    device: DeviceOut
    api_key: str
    note: str = "Store this key on the device now. It is shown only once."


# ---------------------------------------------------------------- Crop criteria


class CropCriteriaOut(ORMModel):
    id: uuid.UUID
    crop_type: CropType
    display_name_sw: str
    display_name_en: str
    max_storage_moisture_pct: Decimal
    moisture_valid_min_pct: Decimal
    moisture_valid_max_pct: Decimal
    humidity_warning_pct: Decimal
    humidity_exposure_hours: Decimal
    max_storage_temp_c: Decimal | None
    stale_after_minutes: int
    moisture_sample_spread_pct: Decimal
    source_reference: str
    notes: str | None
    is_validated: bool
    version: int
    updated_at: datetime


class CropCriteriaUpdateIn(BaseModel):
    max_storage_moisture_pct: Decimal | None = Field(default=None, gt=0, lt=100)
    moisture_valid_min_pct: Decimal | None = Field(default=None, ge=0, lt=100)
    moisture_valid_max_pct: Decimal | None = Field(default=None, gt=0, le=100)
    humidity_warning_pct: Decimal | None = Field(default=None, gt=0, le=100)
    humidity_exposure_hours: Decimal | None = Field(default=None, gt=0, le=720)
    max_storage_temp_c: Decimal | None = Field(default=None, gt=-20, lt=80)
    clear_max_storage_temp: bool = False
    stale_after_minutes: int | None = Field(default=None, gt=0, le=10080)
    moisture_sample_spread_pct: Decimal | None = Field(default=None, gt=0, le=20)
    source_reference: str | None = Field(default=None, min_length=10, max_length=4000)
    notes: str | None = Field(default=None, max_length=4000)
    is_validated: bool | None = None

    @model_validator(mode="after")
    def _source_needed(self) -> "CropCriteriaUpdateIn":
        changes_values = any(
            getattr(self, f) is not None
            for f in (
                "max_storage_moisture_pct",
                "moisture_valid_min_pct",
                "moisture_valid_max_pct",
                "humidity_warning_pct",
                "humidity_exposure_hours",
                "max_storage_temp_c",
                "moisture_sample_spread_pct",
            )
        )
        if changes_values and not self.source_reference:
            raise ValueError("source_reference is required when criteria values change")
        return self


# ---------------------------------------------------------------- Audit


class AuditLogOut(ORMModel):
    id: uuid.UUID
    actor_id: uuid.UUID | None
    actor_name: str | None = None
    action: str
    entity_type: str
    entity_id: str | None
    details: dict | None
    ip_address: str | None
    created_at: datetime
