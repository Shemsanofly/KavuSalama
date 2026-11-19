"""Row-level access scoping. Every query for user-owned data goes through these helpers so
authorization is enforced in one place (and in the backend, not only the UI)."""

import uuid

from sqlalchemy import Select, exists, select
from sqlalchemy.orm import Session

from app.core.errors import forbidden, not_found
from app.models import Alert, BatchShare, Device, GrainBatch, User
from app.models.enums import Role


def visible_batches(user: User) -> Select:
    q = select(GrainBatch)
    if user.role == Role.ADMIN:
        return q
    if user.role == Role.FARMER:
        return q.where(GrainBatch.owner_id == user.id)
    # Officers: only batches explicitly shared with them.
    return q.where(
        exists().where(BatchShare.batch_id == GrainBatch.id, BatchShare.officer_id == user.id)
    )


def get_visible_batch(db: Session, user: User, batch_id: uuid.UUID) -> GrainBatch:
    batch = db.scalar(visible_batches(user).where(GrainBatch.id == batch_id))
    if not batch:
        raise not_found("Batch")
    return batch


def can_edit_batch(user: User, batch: GrainBatch) -> bool:
    return user.role == Role.ADMIN or (user.role == Role.FARMER and batch.owner_id == user.id)


def get_editable_batch(db: Session, user: User, batch_id: uuid.UUID) -> GrainBatch:
    batch = get_visible_batch(db, user, batch_id)
    if not can_edit_batch(user, batch):
        raise forbidden("Only the batch owner can change this batch")
    return batch


def visible_alerts(user: User) -> Select:
    q = select(Alert)
    if user.role == Role.ADMIN:
        return q
    if user.role == Role.FARMER:
        return q.where(Alert.owner_id == user.id)
    return q.where(
        exists().where(BatchShare.batch_id == Alert.batch_id, BatchShare.officer_id == user.id)
    )


def visible_devices(user: User) -> Select:
    q = select(Device)
    if user.role == Role.ADMIN:
        return q
    if user.role == Role.FARMER:
        return q.where(Device.owner_id == user.id)
    return q.where(Device.id.is_(None))  # officers have no device access
