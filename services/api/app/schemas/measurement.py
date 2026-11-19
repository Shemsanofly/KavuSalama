import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field

from app.models.enums import MeasurementSource, MoistureMethod, QualityStatus
from app.schemas.common import ORMModel

# Physical bounds: anything outside is impossible and rejected outright (HTTP 422).
# Values that are possible but implausible are stored and flagged by the rules engine.
Pct = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]
TempC = Annotated[Decimal, Field(ge=-40, le=85, max_digits=5, decimal_places=2)]


class TelemetryIn(BaseModel):
    event_id: str = Field(min_length=4, max_length=100, pattern=r"^[A-Za-z0-9_.:\-]+$")
    device_id: str = Field(min_length=2, max_length=64, description="Device code, e.g. KS-001")
    measured_at: AwareDatetime
    temperature_c: TempC | None = None
    relative_humidity_pct: Pct | None = None
    grain_moisture_pct: Pct | None = None
    moisture_source: MoistureMethod | None = None
    battery_pct: int | None = Field(default=None, ge=0, le=100)
    rssi_dbm: int | None = Field(default=None, ge=-150, le=0)
    firmware_version: str | None = Field(default=None, max_length=40)
    simulated: bool = False


class ManualMeasurementIn(BaseModel):
    event_id: str | None = Field(
        default=None,
        min_length=8,
        max_length=100,
        pattern=r"^[A-Za-z0-9_.:\-]+$",
        description="Client-generated idempotency key (UUID recommended)",
    )
    measured_at: AwareDatetime
    grain_moisture_pct: Pct | None = None
    temperature_c: TempC | None = None
    relative_humidity_pct: Pct | None = None
    moisture_method: MoistureMethod = MoistureMethod.MANUAL_ENTRY
    note: str | None = Field(default=None, max_length=1000)


class MeasurementOut(ORMModel):
    id: uuid.UUID
    event_id: str
    device_id: uuid.UUID | None
    batch_id: uuid.UUID
    grain_moisture_pct: Decimal | None
    temperature_c: Decimal | None
    relative_humidity_pct: Decimal | None
    source: MeasurementSource
    moisture_method: MoistureMethod | None
    quality_status: QualityStatus
    quality_notes: list | None
    measured_at: datetime
    received_at: datetime
    is_simulated: bool
    battery_pct: int | None
    note: str | None


class RuleResultOut(BaseModel):
    rule_code: str
    status: str
    severity: str
    triggering_condition: str
    title: dict[str, str]
    explanation: dict[str, str]
    recommended_action: dict[str, str]
    raises_alert: bool
    rule_version: str


class IngestResultOut(BaseModel):
    status: str  # "stored" | "duplicate"
    measurement_id: uuid.UUID
    batch_id: uuid.UUID
    quality_status: QualityStatus
    is_simulated: bool
    evaluations: list[RuleResultOut] = []
    alerts_raised: list[uuid.UUID] = []
