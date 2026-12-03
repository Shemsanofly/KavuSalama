import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPk, utcnow


class SmsMessage(UUIDPk, Base):
    """Two-way SMS log: commands received from basic phones (IN) and the replies (OUT).

    The sender's number is stored only as a SHA-256 hash (for per-number limits and replay
    detection) plus a masked form; the account it belongs to is linked through user_id.
    """

    __tablename__ = "sms_messages"
    __table_args__ = (
        CheckConstraint("direction IN ('IN', 'OUT')", name="direction"),
        UniqueConstraint(
            "direction", "provider", "provider_message_id", name="uq_sms_messages_provider_id"
        ),
        Index("ix_sms_messages_phone_hash_created", "phone_hash", "created_at"),
    )

    direction: Mapped[str] = mapped_column(String(3), nullable=False)  # IN | OUT
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(128))
    phone_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    phone_masked: Mapped[str | None] = mapped_column(String(32))
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    in_reply_to_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sms_messages.id", ondelete="CASCADE")
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    command: Mapped[str | None] = mapped_column(String(16))
    outcome: Mapped[str | None] = mapped_column(String(40))
    # IN: PROCESSED | IGNORED; OUT: PENDING | SENT | FAILED | NOT_SENT
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
