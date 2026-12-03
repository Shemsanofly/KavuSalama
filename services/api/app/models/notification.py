import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPk, utcnow


class Notification(UUIDPk, Base):
    """Outbox of alert notifications (e.g. SMS for critical alerts).

    Rows are written in the same transaction as the alert, then sent by a dispatcher, so
    telemetry ingestion never waits for the SMS provider and nothing is lost or sent twice.
    """

    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("alert_id", "user_id", "channel", name="uq_notifications_once"),
    )

    alert_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[str] = mapped_column(String(16), nullable=False)  # "sms"
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    # PENDING | SENT | FAILED | SKIPPED
    provider: Mapped[str | None] = mapped_column(String(32))
    recipient_masked: Mapped[str | None] = mapped_column(String(32))
    params: Mapped[list | None] = mapped_column(JSONB)
    provider_message_id: Mapped[str | None] = mapped_column(String(128))
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
