import uuid
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk
from app.models.enums import CropType


class CropCriteria(UUIDPk, Timestamps, Base):
    """Administrator-configured, source-referenced criteria used by the rules engine.

    Values are never treated as a guarantee of safety. They are criteria the rules engine
    compares measurements against. Each row must cite the guidance it is based on and can be
    flagged as validated by an administrator after local review.
    """

    __tablename__ = "crop_criteria"
    __table_args__ = (
        CheckConstraint(
            "moisture_valid_min_pct < max_storage_moisture_pct "
            "AND max_storage_moisture_pct < moisture_valid_max_pct",
            name="moisture_ranges_ordered",
        ),
        CheckConstraint(
            "humidity_warning_pct > 0 AND humidity_warning_pct <= 100", name="humidity_range"
        ),
        CheckConstraint("humidity_exposure_hours > 0", name="exposure_positive"),
        CheckConstraint("stale_after_minutes > 0", name="stale_positive"),
        CheckConstraint("moisture_sample_spread_pct > 0", name="spread_positive"),
    )

    crop_type: Mapped[CropType] = mapped_column(
        Enum(CropType, native_enum=False, length=32, validate_strings=True),
        unique=True,
        nullable=False,
    )
    max_storage_moisture_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    moisture_valid_min_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    moisture_valid_max_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    humidity_warning_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    humidity_exposure_hours: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    max_storage_temp_c: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    stale_after_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=180)
    # Max difference (percentage points) between samples of one assessment before the batch is
    # flagged as unevenly dried. Project default; review locally like the other criteria.
    moisture_sample_spread_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("2.0"), server_default="2.0"
    )
    source_reference: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    is_validated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    display_name_sw: Mapped[str] = mapped_column(String(60), nullable=False)
    display_name_en: Mapped[str] = mapped_column(String(60), nullable=False)
