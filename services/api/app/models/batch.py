import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPk, utcnow
from app.models.enums import BatchStatus, CropType, QuantityUnit


def _enum(e: type) -> Enum:
    return Enum(e, native_enum=False, length=32, validate_strings=True)


class GrainBatch(UUIDPk, Timestamps, Base):
    __tablename__ = "grain_batches"
    __table_args__ = (
        CheckConstraint("quantity_value IS NULL OR quantity_value > 0", name="quantity_positive"),
        Index("ix_grain_batches_owner_status", "owner_id", "status"),
    )

    batch_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    crop_type: Mapped[CropType] = mapped_column(_enum(CropType), nullable=False)
    harvest_date: Mapped[date] = mapped_column(Date, nullable=False)
    quantity_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    quantity_unit: Mapped[QuantityUnit] = mapped_column(
        _enum(QuantityUnit), nullable=False, default=QuantityUnit.KG
    )
    storage_location: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[BatchStatus] = mapped_column(
        _enum(BatchStatus), nullable=False, default=BatchStatus.REGISTERED
    )
    status_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    notes: Mapped[str | None] = mapped_column(Text)

    owner = relationship("User", foreign_keys=[owner_id])
    shares: Mapped[list["BatchShare"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan"
    )


class BatchShare(UUIDPk, Base):
    """Explicit grant allowing an agricultural officer to view a farmer's batch."""

    __tablename__ = "batch_shares"
    __table_args__ = (UniqueConstraint("batch_id", "officer_id", name="uq_batch_shares_pair"),)

    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("grain_batches.id", ondelete="CASCADE"), nullable=False
    )
    officer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    shared_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    batch: Mapped[GrainBatch] = relationship(back_populates="shares")
    officer = relationship("User", foreign_keys=[officer_id])


class Inspection(UUIDPk, Base):
    __tablename__ = "inspections"
    __table_args__ = (
        CheckConstraint(
            "observed_moisture_pct IS NULL OR "
            "(observed_moisture_pct >= 0 AND observed_moisture_pct <= 100)",
            name="observed_moisture_range",
        ),
    )

    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("grain_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False)
    recommendation: Mapped[str | None] = mapped_column(Text)
    observed_moisture_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    author = relationship("User", foreign_keys=[author_id])
