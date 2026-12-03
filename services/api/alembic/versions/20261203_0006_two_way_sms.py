"""two-way SMS log

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-03 22:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sms_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("direction", sa.String(3), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("provider_message_id", sa.String(128), nullable=True),
        sa.Column("phone_hash", sa.String(64), nullable=False),
        sa.Column("phone_masked", sa.String(32), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("in_reply_to_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("command", sa.String(16), nullable=True),
        sa.Column("outcome", sa.String(40), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("direction IN ('IN', 'OUT')", name=op.f("ck_sms_messages_direction")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_sms_messages_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["in_reply_to_id"], ["sms_messages.id"],
            name=op.f("fk_sms_messages_in_reply_to_id_sms_messages"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sms_messages")),
        sa.UniqueConstraint(
            "direction", "provider", "provider_message_id", name="uq_sms_messages_provider_id"
        ),
    )
    op.create_index(
        "ix_sms_messages_phone_hash_created", "sms_messages", ["phone_hash", "created_at"]
    )
    op.create_index(op.f("ix_sms_messages_user_id"), "sms_messages", ["user_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_sms_messages_user_id"), table_name="sms_messages")
    op.drop_index("ix_sms_messages_phone_hash_created", table_name="sms_messages")
    op.drop_table("sms_messages")
