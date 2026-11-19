import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, Timestamps, UUIDPk


class Device(UUIDPk, Timestamps, Base):
    __tablename__ = "devices"

    device_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Device identifier assigned by Huawei IoTDA (e.g. "<product_id>_<node_id>").
    iotda_device_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    firmware_version: Mapped[str | None] = mapped_column(String(40))
    is_simulator: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    supports_battery: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Credentials for direct HTTPS ingestion. Only a SHA-256 hash of the random key is stored.
    api_key_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    api_key_prefix: Mapped[str | None] = mapped_column(String(12))
    credentials_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_battery_pct: Mapped[int | None] = mapped_column(Integer)
    last_rssi_dbm: Mapped[int | None] = mapped_column(Integer)
    offline_alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)

    owner = relationship("User", foreign_keys=[owner_id])
    assignments: Mapped[list["DeviceAssignment"]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )


class DeviceAssignment(UUIDPk, Base):
    __tablename__ = "device_assignments"
    __table_args__ = (
        # At most one *active* assignment per device and per batch.
        Index(
            "uq_device_assignments_active_device",
            "device_id",
            unique=True,
            postgresql_where=text("unassigned_at IS NULL"),
        ),
        Index(
            "uq_device_assignments_active_batch",
            "batch_id",
            unique=True,
            postgresql_where=text("unassigned_at IS NULL"),
        ),
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("grain_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    assigned_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    unassigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)

    device: Mapped[Device] = relationship(back_populates="assignments")
    batch = relationship("GrainBatch")
