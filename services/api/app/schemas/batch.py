import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.models.enums import BatchStatus, CropType, Language, QuantityUnit
from app.schemas.common import ORMModel


class BatchCreateIn(BaseModel):
    # Optional client-generated UUID. Makes offline creation idempotent: replaying the same
    # request returns the batch created the first time instead of a duplicate.
    id: uuid.UUID | None = None
    crop_type: CropType = CropType.MAIZE
    harvest_date: date
    quantity_value: Decimal | None = Field(default=None, gt=0, le=10_000_000)
    quantity_unit: QuantityUnit = QuantityUnit.KG
    storage_location: str = Field(min_length=2, max_length=160)
    notes: str | None = Field(default=None, max_length=2000)
    owner_id: uuid.UUID | None = Field(
        default=None, description="Administrators only: create on behalf of a farmer"
    )

    @field_validator("harvest_date")
    @classmethod
    def _not_future(cls, v: date) -> date:
        if v > datetime.now(UTC).date():
            raise ValueError("Harvest date cannot be in the future")
        if v.year < 2000:
            raise ValueError("Harvest date is not plausible")
        return v


class BatchUpdateIn(BaseModel):
    harvest_date: date | None = None
    quantity_value: Decimal | None = Field(default=None, gt=0, le=10_000_000)
    quantity_unit: QuantityUnit | None = None
    storage_location: str | None = Field(default=None, min_length=2, max_length=160)
    status: BatchStatus | None = None
    notes: str | None = Field(default=None, max_length=2000)
    # Optimistic concurrency for offline edits: the batch's updated_at the edit was based on.
    expected_updated_at: datetime | None = None

    @field_validator("harvest_date")
    @classmethod
    def _not_future(cls, v: date | None) -> date | None:
        if v and v > datetime.now(UTC).date():
            raise ValueError("Harvest date cannot be in the future")
        return v


class DeviceBrief(ORMModel):
    id: uuid.UUID
    device_code: str
    name: str
    is_simulator: bool
    last_seen_at: datetime | None
    connection_status: str = "UNKNOWN"


class LatestReadings(BaseModel):
    grain_moisture_pct: Decimal | None = None
    grain_moisture_measured_at: datetime | None = None
    grain_moisture_source: str | None = None
    grain_moisture_method: str | None = None
    grain_moisture_is_simulated: bool = False
    temperature_c: Decimal | None = None
    relative_humidity_pct: Decimal | None = None
    environment_measured_at: datetime | None = None
    environment_is_simulated: bool = False
    last_received_at: datetime | None = None


class MoistureEvaluation(BaseModel):
    status: str
    severity: str
    triggering_condition: str
    title: dict[str, str]
    explanation: dict[str, str]
    recommended_action: dict[str, str]
    rule_version: str


class BatchOut(ORMModel):
    id: uuid.UUID
    batch_code: str
    owner_id: uuid.UUID
    owner_name: str | None = None
    crop_type: CropType
    harvest_date: date
    quantity_value: Decimal | None
    quantity_unit: QuantityUnit
    storage_location: str
    status: BatchStatus
    status_changed_at: datetime
    notes: str | None
    created_at: datetime
    updated_at: datetime
    device: DeviceBrief | None = None
    monitoring_status: str | None = None
    open_alert_count: int = 0
    latest: LatestReadings | None = None


class BatchDetailOut(BatchOut):
    moisture_evaluation: MoistureEvaluation | None = None
    criteria_max_moisture_pct: Decimal | None = None
    criteria_validated: bool | None = None
    shared_with: list[dict] = []
    allowed_transitions: list[BatchStatus] = []
    can_edit: bool = False


class ShareIn(BaseModel):
    officer_identifier: str = Field(min_length=3, max_length=254)


class AssistantIn(BaseModel):
    question: str | None = Field(default=None, max_length=300)
    language: Language | None = None


class InspectionIn(BaseModel):
    notes: str = Field(min_length=2, max_length=4000)
    recommendation: str | None = Field(default=None, max_length=4000)
    observed_moisture_pct: Decimal | None = Field(default=None, ge=0, le=100)


class InspectionOut(ORMModel):
    id: uuid.UUID
    batch_id: uuid.UUID
    author_id: uuid.UUID | None
    author_name: str | None = None
    notes: str
    recommendation: str | None
    observed_moisture_pct: Decimal | None
    created_at: datetime
