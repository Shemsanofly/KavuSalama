import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPk, utcnow
from app.models.enums import MeasurementSource, MoistureMethod, QualityStatus


def _enum(e: type) -> Enum:
    return Enum(e, native_enum=False, length=32, validate_strings=True)


class Measurement(UUIDPk, Base):
    """A single observation. Any of the three physical values may be absent.

    Grain moisture is sampled periodically (or entered manually) whereas temperature and
    relative humidity are measured continuously by the device. Missing values are stored as
    NULL and are never back-filled or interpolated.
    """

    __tablename__ = "measurements"
    __table_args__ = (
        CheckConstraint(
            "grain_moisture_pct IS NULL OR (grain_moisture_pct >= 0 AND grain_moisture_pct <= 100)",
            name="moisture_physical",
        ),
        CheckConstraint(
            "relative_humidity_pct IS NULL OR "
            "(relative_humidity_pct >= 0 AND relative_humidity_pct <= 100)",
            name="humidity_physical",
        ),
        CheckConstraint(
            "temperature_c IS NULL OR (temperature_c >= -40 AND temperature_c <= 85)",
            name="temperature_physical",
        ),
        CheckConstraint(
            "grain_moisture_pct IS NOT NULL OR temperature_c IS NOT NULL "
            "OR relative_humidity_pct IS NOT NULL",
            name="has_value",
        ),
        Index("ix_measurements_batch_time", "batch_id", "measured_at"),
        Index("ix_measurements_device_time", "device_id", "measured_at"),
    )

    event_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("devices.id", ondelete="SET NULL")
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("grain_batches.id", ondelete="CASCADE"), nullable=False
    )
    grain_moisture_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    temperature_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    relative_humidity_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    source: Mapped[MeasurementSource] = mapped_column(_enum(MeasurementSource), nullable=False)
    moisture_method: Mapped[MoistureMethod | None] = mapped_column(_enum(MoistureMethod))
    quality_status: Mapped[QualityStatus] = mapped_column(
        _enum(QualityStatus), nullable=False, default=QualityStatus.VALID
    )
    quality_notes: Mapped[list | None] = mapped_column(JSONB)
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    battery_pct: Mapped[int | None] = mapped_column(Integer)
    recorded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    note: Mapped[str | None] = mapped_column(Text)
    raw_payload: Mapped[dict | None] = mapped_column(JSONB)
