"""Alert notifications (SMS for critical alerts via Huawei Cloud Message & SMS).

Flow: `queue_for_alert` writes a PENDING row in the alert's transaction (only for newly
created alerts, so repeats of the same open alert never re-send). `dispatch_pending` sends
them through the configured provider and is called after requests that can raise alerts and
by the periodic monitor job.

Providers (KS_SMS_PROVIDER): "disabled" (default), "console" (development: logs the message
instead of sending), "huawei" (Huawei Cloud MSGSMS batchSendSms), "africastalking"
(Africa's Talking, plain text from a Tanzanian shortcode or sender ID).
"""

from __future__ import annotations

from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.integrations.africastalking.client import AfricasTalkingClient
from app.integrations.huawei_sms.client import HuaweiSmsClient, SmsResult
from app.models import Alert, GrainBatch, Notification, User
from app.models.enums import AlertSeverity

log = get_logger(__name__)
MAX_ATTEMPTS = 3
SEVERITY_RANK = {AlertSeverity.INFO: 0, AlertSeverity.WARNING: 1, AlertSeverity.CRITICAL: 2}


def mask_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    return phone[:5] + "*" * max(len(phone) - 8, 0) + phone[-3:]


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def sms_available() -> bool:
    return get_settings().sms_provider in ("console", "huawei", "africastalking")


def queue_for_alert(db: Session, alert: Alert) -> Notification | None:
    """Queue an SMS for a newly created alert if severity, opt-in and phone allow it."""
    s = get_settings()
    if not sms_available() or alert.owner_id is None:
        return None
    if SEVERITY_RANK[alert.severity] < SEVERITY_RANK[AlertSeverity(s.sms_min_severity)]:
        return None
    user = db.get(User, alert.owner_id)
    if not user or not user.is_active:
        return None
    reason = None
    if not user.notification_preferences.get("sms"):
        reason = "opted_out"
    elif not user.phone:
        reason = "no_phone"
    elif alert.is_simulated and not s.sms_include_simulated:
        reason = "simulated"
    lang = user.preferred_language.value
    place = None
    if alert.batch_id:
        batch = db.get(GrainBatch, alert.batch_id)
        place = batch.batch_code if batch else None
    params = [
        _clip(alert.title[lang], s.sms_param_max_len),
        _clip(place or (alert.device.device_code if alert.device else "-"), s.sms_param_max_len),
        _clip(alert.recommended_action[lang], s.sms_param_max_len),
    ]
    row = Notification(
        alert_id=alert.id,
        user_id=user.id,
        channel="sms",
        status="SKIPPED" if reason else "PENDING",
        error=reason,
        provider=s.sms_provider,
        recipient_masked=mask_phone(user.phone),
        params=params,
    )
    try:
        with db.begin_nested():
            db.add(row)
    except IntegrityError:
        return None  # already queued for this alert
    return row


@lru_cache
def _huawei_client() -> HuaweiSmsClient:
    s = get_settings()
    return HuaweiSmsClient(
        access_url=s.huawei_sms_url,
        app_key=s.huawei_sms_app_key,
        app_secret=s.huawei_sms_app_secret,
        sender=s.huawei_sms_sender,
        template_id=s.huawei_sms_template_id,
        status_callback=s.huawei_sms_status_callback or None,
    )


@lru_cache
def _africastalking_client() -> AfricasTalkingClient:
    s = get_settings()
    return AfricasTalkingClient(
        username=s.africastalking_username,
        api_key=s.africastalking_api_key,
        sender=s.africastalking_sender or None,
        sandbox=s.africastalking_sandbox,
    )


def alert_text(params: list[str]) -> str:
    """Plain-text alert for providers without templates: title, place, action."""
    title, place, action = (params + ["", "", ""])[:3]
    return f"KavuSalama: {title} ({place}). {action}"


def _send(
    provider: str,
    phone: str,
    params: list[str],
    template_id: str | None = None,
    text: str | None = None,
) -> SmsResult:
    """Template providers (Huawei) use `params`; plain-text providers use `text`, or the
    alert layout built from `params` when no text is given."""
    if provider == "console":
        log.info("sms_console", to=mask_phone(phone), text=text or " | ".join(params))
        return SmsResult(True, message_id="console")
    if provider == "huawei":
        return _huawei_client().send(phone, params, template_id=template_id)
    if provider == "africastalking":
        return _africastalking_client().send(phone, text or alert_text(params))
    return SmsResult(False, code="disabled")


def dispatch_pending(db: Session, sender=_send, limit: int = 50) -> dict:
    """Send queued notifications. Network errors are retried up to MAX_ATTEMPTS."""
    rows = db.scalars(
        select(Notification)
        .where(Notification.status == "PENDING")
        .order_by(Notification.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    sent = failed = 0
    for row in rows:
        user = db.get(User, row.user_id)
        if not user or not user.phone:
            row.status, row.error = "SKIPPED", "no_phone"
            continue
        row.attempts += 1
        try:
            result = sender(row.provider or "disabled", user.phone, row.params or [])
        except Exception as exc:  # noqa: BLE001 - provider/network failure: retry later
            result = SmsResult(False, code="network", description=str(exc)[:200])
        if result.ok:
            row.status, row.sent_at = "SENT", datetime.now(UTC)
            row.provider_message_id = result.message_id
            row.error = None
            sent += 1
        else:
            row.error = f"{result.code}: {result.description or ''}".strip()
            if result.code == "network" and row.attempts < MAX_ATTEMPTS:
                continue  # stays PENDING
            row.status = "FAILED"
            failed += 1
            log.warning("sms_failed", notification_id=str(row.id), code=result.code)
    db.commit()
    return {"sent": sent, "failed": failed}


def dispatch_in_background() -> None:
    """Entry point for FastAPI BackgroundTasks (own session, never raises)."""
    if not sms_available():
        return
    try:
        with SessionLocal() as db:
            dispatch_pending(db)
    except Exception:  # noqa: BLE001
        log.exception("sms_dispatch_failed")
