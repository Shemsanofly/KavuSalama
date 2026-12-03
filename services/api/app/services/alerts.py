"""Turns rule results into persistent, deduplicated alerts and handles farmer actions."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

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


@dataclass(frozen=True)
class ClientAction:
    """An action recorded on a phone (possibly offline) and synced later."""

    action_id: uuid.UUID | None = None
    recorded_at: datetime | None = None


NO_CLIENT = ClientAction()
MAX_CLIENT_AGE = timedelta(days=30)


def _replayed(db: Session, client: ClientAction) -> AlertAction | None:
    if client.action_id is None:
        return None
    return db.scalar(select(AlertAction).where(AlertAction.client_action_id == client.action_id))


def _recorded_at(client: ClientAction, now: datetime) -> datetime | None:
    """The phone's time of the action, kept only when plausible (not future, not too old)."""
    t = client.recorded_at
    if t is None:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=UTC)
    return t if now - MAX_CLIENT_AGE <= t <= now + timedelta(minutes=5) else None


def _action(alert, user, action_type, note, client: ClientAction, now: datetime) -> AlertAction:
    return AlertAction(
        alert_id=alert.id,
        user_id=user.id,
        action_type=action_type,
        note=note,
        client_action_id=client.action_id,
        client_recorded_at=_recorded_at(client, now),
    )


def acknowledge(
    db: Session, alert: Alert, user: User, note: str | None, client: ClientAction = NO_CLIENT
) -> Alert:
    if _replayed(db, client):
        return alert  # the same offline action was already synced
    if alert.status == AlertStatus.RESOLVED:
        if client.action_id is not None:
            return alert  # resolved meanwhile: the queued acknowledgement is no longer needed
        raise bad_request("alert_resolved", "This alert is already resolved")
    now = datetime.now(UTC)
    if alert.status == AlertStatus.OPEN:
        alert.status = AlertStatus.ACKNOWLEDGED
        alert.acknowledged_at = _recorded_at(client, now) or now
        alert.acknowledged_by_id = user.id
        db.add(_action(alert, user, AlertActionType.ACKNOWLEDGED, note, client, now))
    elif note:
        db.add(_action(alert, user, AlertActionType.NOTE, note, client, now))
    return alert


def resolve(
    db: Session, alert: Alert, user: User, note: str | None, client: ClientAction = NO_CLIENT
) -> Alert:
    if _replayed(db, client):
        return alert
    if alert.status == AlertStatus.RESOLVED:
        if client.action_id is not None:
            return alert
        raise bad_request("alert_resolved", "This alert is already resolved")
    now = datetime.now(UTC)
    when = _recorded_at(client, now) or now
    if alert.acknowledged_at is None:
        alert.acknowledged_at = when
        alert.acknowledged_by_id = user.id
    alert.status = AlertStatus.RESOLVED
    alert.resolved_at = when
    alert.resolved_by_id = user.id
    db.add(_action(alert, user, AlertActionType.RESOLVED, note, client, now))
    return alert


def add_note(
    db: Session,
    alert: Alert,
    user: User,
    note: str,
    corrective: bool,
    client: ClientAction = NO_CLIENT,
) -> AlertAction:
    existing = _replayed(db, client)
    if existing:
        return existing
    action_type = AlertActionType.CORRECTIVE_ACTION if corrective else AlertActionType.NOTE
    action = _action(alert, user, action_type, note, client, datetime.now(UTC))
    db.add(action)
    return action
