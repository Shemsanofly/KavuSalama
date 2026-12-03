"""Turns rule results into persistent, deduplicated alerts and handles farmer actions."""

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import bad_request
from app.models import Alert, AlertAction, User
from app.models.enums import AlertActionType, AlertStatus
from app.rules.engine import RuleResult
from app.services import notifications

# Which open alerts a new result makes obsolete (the condition is no longer present).
CLEARS: dict[str, tuple[str, ...]] = {
    "MOISTURE_CRITERION_MET": ("MOISTURE_ABOVE_CRITERION", "MOISTURE_INVALID"),
    "MOISTURE_ABOVE_CRITERION": ("MOISTURE_INVALID",),
}

DEVICE_SCOPED_RULES = {"DEVICE_OFFLINE"}


def dedup_key(rule_code: str, batch_id: uuid.UUID | None, device_id: uuid.UUID | None) -> str:
    if rule_code in DEVICE_SCOPED_RULES:
        return f"{rule_code}:-:{device_id or '-'}"
    return f"{rule_code}:{batch_id or '-'}:-"


def _open_alert(db: Session, key: str) -> Alert | None:
    return db.scalar(
        select(Alert)
        .where(Alert.dedup_key == key, Alert.status != AlertStatus.RESOLVED)
        .with_for_update()
    )


def raise_alert(
    db: Session,
    result: RuleResult,
    *,
    owner_id: uuid.UUID | None,
    batch_id: uuid.UUID | None,
    device_id: uuid.UUID | None,
    measurement_id: uuid.UUID | None = None,
    is_simulated: bool = False,
    now: datetime | None = None,
) -> Alert:
    now = now or datetime.now(UTC)
    key = dedup_key(result.rule_code, batch_id, device_id)
    fields = {
        "severity": result.severity,
        "rule_version": result.rule_version,
        "triggering_condition": result.triggering_condition,
        "title": result.title,
        "explanation": result.explanation,
        "recommended_action": result.recommended_action,
        "context": result.params,
        "is_simulated": is_simulated,
    }
    existing = _open_alert(db, key)
    if existing is None:
        alert = Alert(
            dedup_key=key,
            rule_code=result.rule_code,
            owner_id=owner_id,
            batch_id=batch_id,
            device_id=device_id,
            triggering_measurement_id=measurement_id,
            first_triggered_at=now,
            last_triggered_at=now,
            **fields,
        )
        try:
            with db.begin_nested():
                db.add(alert)
            notifications.queue_for_alert(db, alert)  # SMS for new critical alerts
            return alert
        except IntegrityError:
            existing = _open_alert(db, key)  # concurrent insert won the race
            if existing is None:
                raise
    for name, value in fields.items():
        setattr(existing, name, value)
    existing.occurrence_count += 1
    existing.last_triggered_at = now
    existing.condition_cleared_at = None
    if measurement_id:
        existing.triggering_measurement_id = measurement_id
    return existing


def clear_conditions(
    db: Session,
    rule_codes: Iterable[str],
    *,
    batch_id: uuid.UUID | None,
    device_id: uuid.UUID | None,
    now: datetime | None = None,
) -> int:
    """Mark open alerts whose condition is no longer present. They still need a person to
    resolve them, so the farmer sees that the situation changed without losing history."""
    now = now or datetime.now(UTC)
    keys = [dedup_key(code, batch_id, device_id) for code in rule_codes]
    if not keys:
        return 0
    alerts = db.scalars(
        select(Alert).where(
            Alert.dedup_key.in_(keys),
            Alert.status != AlertStatus.RESOLVED,
            Alert.condition_cleared_at.is_(None),
        )
    ).all()
    for alert in alerts:
        alert.condition_cleared_at = now
    return len(alerts)


def acknowledge(db: Session, alert: Alert, user: User, note: str | None) -> Alert:
    if alert.status == AlertStatus.RESOLVED:
        raise bad_request("alert_resolved", "This alert is already resolved")
    if alert.status == AlertStatus.OPEN:
        alert.status = AlertStatus.ACKNOWLEDGED
        alert.acknowledged_at = datetime.now(UTC)
        alert.acknowledged_by_id = user.id
        db.add(
            AlertAction(
                alert_id=alert.id,
                user_id=user.id,
                action_type=AlertActionType.ACKNOWLEDGED,
                note=note,
            )
        )
    elif note:
        db.add(
            AlertAction(
                alert_id=alert.id, user_id=user.id, action_type=AlertActionType.NOTE, note=note
            )
        )
    return alert


def resolve(db: Session, alert: Alert, user: User, note: str | None) -> Alert:
    if alert.status == AlertStatus.RESOLVED:
        raise bad_request("alert_resolved", "This alert is already resolved")
    now = datetime.now(UTC)
    if alert.acknowledged_at is None:
        alert.acknowledged_at = now
        alert.acknowledged_by_id = user.id
    alert.status = AlertStatus.RESOLVED
    alert.resolved_at = now
    alert.resolved_by_id = user.id
    db.add(
        AlertAction(
            alert_id=alert.id, user_id=user.id, action_type=AlertActionType.RESOLVED, note=note
        )
    )
    return alert


def add_note(db: Session, alert: Alert, user: User, note: str, corrective: bool) -> AlertAction:
    action = AlertAction(
        alert_id=alert.id,
        user_id=user.id,
        action_type=AlertActionType.CORRECTIVE_ACTION if corrective else AlertActionType.NOTE,
        note=note,
    )
    db.add(action)
    return action
