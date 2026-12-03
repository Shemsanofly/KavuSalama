"""Two-way SMS for farmers with basic phones and no mobile internet.

A farmer texts a short command to the KavuSalama number; the reply is sent back by SMS.

    KAVU MZ-123 13.2 13.5 14.0   record handheld-meter readings (DRY in English)
    HALI [MZ-123]                status of one or all active batches (STATUS)
    SAWA [MZ-123]                acknowledge open alerts (OK / ACK)
    MSAADA                       list of commands (HELP)

The sender is identified by the phone number on their KavuSalama account; unknown numbers
get no reply (no SMS credit is spent on them). Readings go through the same ingestion and
rule engine as the app, so alerts, the device LEDs and the history all stay consistent. The
reply carries the same cautious advice as the app: meeting the moisture criterion is never
presented as proof that grain is safe.

Transport is provider neutral: routes/sms.py turns a provider's webhook into an `Inbound`.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.integrations.huawei_sms.client import SmsResult
from app.models import Alert, GrainBatch, SmsMessage, User
from app.models.enums import AlertStatus, BatchStatus, MoistureMethod
from app.rules import engine
from app.services import alerts as alert_service
from app.services import notifications, telemetry
from app.services.batches import build_summaries
from app.services.indicator import STATUS_TEXT

log = get_logger(__name__)

EAT = ZoneInfo("Africa/Dar_es_Salaam")
MAX_BODY = 480
MAX_SAMPLES = 10
REPLY_PARAMS = 3

KEYWORDS: dict[str, tuple[str, str]] = {
    # keyword -> (command, language of the reply)
    "KAVU": ("dry", "sw"),
    "UNYEVU": ("dry", "sw"),
    "DRY": ("dry", "en"),
    "MOISTURE": ("dry", "en"),
    "HALI": ("status", "sw"),
    "STATUS": ("status", "en"),
    "SAWA": ("ack", "sw"),
    "POKEA": ("ack", "sw"),
    "OK": ("ack", "en"),
    "ACK": ("ack", "en"),
    "MSAADA": ("help", "sw"),
    "HELP": ("help", "en"),
}
PREFIXES = {"KAVUSALAMA", "KS"}  # optional shortcode keyword in front of the command

TEXT: dict[str, dict[str, str]] = {
    "help": {
        "sw": "KavuSalama: KAVU <kundi> <unyevu%> kutuma vipimo (mf. KAVU MZ-1 13.2 13.8); "
        "HALI kuona hali; SAWA <kundi> kupokea tahadhari.",
        "en": "KavuSalama: DRY <batch> <moisture%> to send readings (e.g. DRY MZ-1 13.2 13.8); "
        "STATUS for status; OK <batch> to acknowledge alerts.",
    },
    "MOISTURE_ABOVE_CRITERION": {
        "sw": "{code}: unyevu {value}%{avg} uko juu ya kigezo {limit}%. Endelea kukausha, "
        "kisha pima tena.",
        "en": "{code}: moisture {value}%{avg} is above the {limit}% criterion. Continue "
        "drying, then measure again.",
    },
    "MOISTURE_CRITERION_MET": {
        "sw": "{code}: unyevu {value}%{avg} umefikia kigezo {limit}%. Si uthibitisho wa "
        "usalama: pima sehemu kadhaa, kagua wadudu na ukungu.",
        "en": "{code}: moisture {value}%{avg} meets the {limit}% criterion. Not proof the "
        "grain is safe: measure several points, check pests and mould.",
    },
    "MOISTURE_INVALID": {
        "sw": "{code}: kipimo {value}% si sahihi (kiwango {min}-{max}%). Pima tena kwa "
        "kipimo kilichorekebishwa.",
        "en": "{code}: reading {value}% is not plausible ({min}-{max}%). Measure again with "
        "a calibrated meter.",
    },
    "MOISTURE_UNEVEN": {
        "sw": " Sampuli zinatofautiana ({min}-{max}%): kausha tena sehemu zenye unyevu.",
        "en": " Samples differ ({min}-{max}%): re-dry the wetter parts.",
    },
    "avg": {"sw": " (wastani wa {n})", "en": " (average of {n})"},
    "stored": {
        "sw": "{code}: kipimo kimehifadhiwa.",
        "en": "{code}: reading saved.",
    },
    "status_line": {
        "sw": "{code}: unyevu {moisture} {when}- {status}{alerts}",
        "en": "{code}: moisture {moisture} {when}- {status}{alerts}",
    },
    "alerts_suffix": {"sw": ", tahadhari {n}", "en": ", {n} alert(s)"},
    "more": {"sw": " +{n} zaidi", "en": " +{n} more"},
    "no_batches": {
        "sw": "Huna kundi linaloendelea. Sajili kundi kwenye programu au kwa afisa ugani.",
        "en": "You have no active batch. Register one in the app or with an extension officer.",
    },
    "unknown_batch": {
        "sw": "Kundi {code} halikupatikana. Tuma HALI kuona makundi yako.",
        "en": "Batch {code} not found. Send STATUS to see your batches.",
    },
    "which_batch": {
        "sw": "Taja kundi, mf. KAVU {example} 13.2. Makundi yako: {codes}",
        "en": "Name the batch, e.g. DRY {example} 13.2. Your batches: {codes}",
    },
    "need_values": {
        "sw": "Tuma vipimo vya unyevu 1 hadi 10, mf. KAVU {example} 13.2 13.8",
        "en": "Send 1 to 10 moisture readings, e.g. DRY {example} 13.2 13.8",
    },
    "closed": {"sw": "Kundi {code} limefungwa.", "en": "Batch {code} is closed."},
    "acked": {
        "sw": "Tahadhari {n} zimepokelewa ({codes}). Endelea kufuata ushauri na pima tena.",
        "en": "{n} alert(s) acknowledged ({codes}). Keep following the advice and measure again.",
    },
    "nothing_to_ack": {
        "sw": "Hakuna tahadhari mpya ya kupokea.",
        "en": "No new alerts to acknowledge.",
    },
}


@dataclass(frozen=True)
class Inbound:
    provider: str  # "generic" | "huawei" | "africastalking"
    message_id: str
    sender: str
    text: str
    received_at: datetime | None = None


@dataclass
class Outcome:
    status: str  # "processed" | "duplicate" | "ignored"
    reply: str | None = None
    outcome: str | None = None
    alerts_raised: bool = False
    reply_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Command:
    kind: str  # dry | status | ack | help
    lang: str | None
    args: list[str]


# ---- helpers -----------------------------------------------------------------------------


def normalize_sender(raw: str) -> str:
    """Bring a provider's sender number into the stored E.164 form (+255...)."""
    s = re.sub(r"[\s\-().]", "", raw or "")
    if s.startswith("00"):
        s = "+" + s[2:]
    if s.startswith("0") and len(s) == 10:
        s = "+255" + s[1:]
    if s and s[0] != "+" and s.isdigit():
        s = "+" + s
    return s


def phone_hash(phone: str) -> str:
    """Keyed hash so the log never holds a number that could be brute-forced back."""
    key = get_settings().jwt_secret.encode()
    return hmac.new(key, phone.encode(), hashlib.sha256).hexdigest()


def _find_user(db: Session, phone: str) -> User | None:
    candidates = {phone, phone.lstrip("+")}
    return db.scalar(select(User).where(User.phone.in_(candidates), User.is_active.is_(True)))


def parse(text: str) -> Command | None:
    tokens = (text or "").replace(",", " , ").split()
    # "13,5" is a decimal comma; rejoin "13 , 5" pieces into "13.5".
    joined: list[str] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if (
            t == ","
            and joined
            and i + 1 < len(tokens)
            and joined[-1].isdigit()
            and tokens[i + 1].rstrip("%").isdigit()
        ):
            joined[-1] = f"{joined[-1]}.{tokens[i + 1]}"
            i += 2
            continue
        if t != ",":
            joined.append(t)
        i += 1
    words = [w.strip() for w in joined if w.strip()]
    # A shared shortcode's keyword (or "KS") may come first: "KAVUSALAMA KAVU MZ-1 13.2".
    # It is only dropped when a command follows, so a keyword equal to a command still works.
    keyword = get_settings().sms_inbound_keyword.strip().upper()
    prefixes = PREFIXES | ({keyword} if keyword else set())
    if len(words) > 1 and words[0].upper() in prefixes and words[1].upper() in KEYWORDS:
        words = words[1:]
    if not words:
        return None
    key = words[0].upper().rstrip(":.!")
    if key not in KEYWORDS:
        return None
    kind, lang = KEYWORDS[key]
    return Command(kind=kind, lang=lang, args=words[1:])


def _value(token: str) -> Decimal | None:
    try:
        v = Decimal(token.rstrip("%"))
    except InvalidOperation:
        return None
    return v if v.is_finite() and Decimal(0) <= v <= Decimal(100) else None


def _ascii(text: str) -> str:
    """GSM-friendly text: plain ASCII (Kiswahili needs nothing else)."""
    for a, b in (("–", "-"), ("—", "-"), ("…", "..."), ("’", "'"), ("≤", "<="), ("≥", ">=")):
        text = text.replace(a, b)
    return text.encode("ascii", "ignore").decode()


def split_params(text: str, size: int, count: int = REPLY_PARAMS) -> list[str]:
    """Split a reply over the template's text variables on word boundaries."""
    words, parts, current = text.split(), [], ""
    for w in words:
        candidate = f"{current} {w}" if current else w
        if len(candidate) <= size:
            current = candidate
            continue
        parts.append(current)
        current = w[:size]
        if len(parts) == count:
            break
    if len(parts) < count and current:
        parts.append(current)
    parts = parts[:count]
    # Variables are concatenated by the template, so all but the first carry a leading space.
    out = [p if i == 0 else f" {p}" for i, p in enumerate(parts)]
    while len(out) < count:
        out.append("")
    return [p[:size] for p in out]


def _t(key: str, lang: str, **kw) -> str:
    return TEXT[key][lang].format(**kw)


def _owned_batches(db: Session, user: User) -> list[GrainBatch]:
    return list(
        db.scalars(
            select(GrainBatch)
            .where(GrainBatch.owner_id == user.id, GrainBatch.status != BatchStatus.CLOSED)
            .order_by(GrainBatch.created_at.desc())
        ).all()
    )


def _batch_by_code(db: Session, user: User, code: str) -> GrainBatch | None:
    return db.scalar(
        select(GrainBatch).where(
            GrainBatch.owner_id == user.id,
            func.upper(GrainBatch.batch_code) == code.upper(),
        )
    )


# ---- commands ----------------------------------------------------------------------------


def _cmd_dry(db: Session, user: User, cmd: Command, lang: str, msg: Inbound, when: datetime):
    args = list(cmd.args)
    batch: GrainBatch | None = None
    active = _owned_batches(db, user)
    example = active[0].batch_code if active else "MZ-1"
    if args and _value(args[0]) is None:
        batch = _batch_by_code(db, user, args[0])
        if batch is None:
            return _t("unknown_batch", lang, code=args[0][:20]), "unknown_batch", False
        args = args[1:]
    elif len(active) == 1:
        batch = active[0]
    elif not active:
        return _t("no_batches", lang), "no_batches", False
    else:
        codes = ", ".join(b.batch_code for b in active[:4])
        return _t("which_batch", lang, example=example, codes=codes), "which_batch", False

    values = [_value(a) for a in args]
    if not values or None in values or len(values) > MAX_SAMPLES:
        return _t("need_values", lang, example=batch.batch_code), "bad_values", False
    if batch.status == BatchStatus.CLOSED:
        return _t("closed", lang, code=batch.batch_code), "batch_closed", False

    samples = values if len(values) > 1 else None
    moisture = engine.mean_of_samples(values) if samples else values[0]
    event = hashlib.sha256(f"{msg.provider}:{msg.message_id}".encode()).hexdigest()[:32]
    obs = telemetry.Observation(
        event_id=f"sms-{event}",
        measured_at=when,
        grain_moisture_pct=moisture,
        samples=samples,
        moisture_method=MoistureMethod.MANUAL_ENTRY,
        note="SMS",
        raw={"sms": {"provider": msg.provider, "samples": [str(v) for v in values]}},
    )
    try:
        result = telemetry.record_manual_measurement(db, user, batch, obs)
    except AppError as exc:
        db.rollback()
        log.info("sms_reading_rejected", code=exc.code)
        return _t("need_values", lang, example=batch.batch_code), exc.code, False

    by_code = {e.rule_code: e for e in result.evaluations}
    avg = _t("avg", lang, n=len(values)) if samples else ""
    reply = None
    for code in ("MOISTURE_INVALID", "MOISTURE_ABOVE_CRITERION", "MOISTURE_CRITERION_MET"):
        if code in by_code:
            p = by_code[code].params
            reply = _t(
                code,
                lang,
                code=batch.batch_code,
                avg=avg,
                value=p.get("value"),
                limit=p.get("limit"),
                min=p.get("min"),
                max=p.get("max"),
            )
            outcome = code
            break
    if reply is None:
        reply, outcome = _t("stored", lang, code=batch.batch_code), "stored"
    if "MOISTURE_UNEVEN" in by_code:
        p = by_code["MOISTURE_UNEVEN"].params
        reply += _t("MOISTURE_UNEVEN", lang, min=p.get("min"), max=p.get("max"))
    return reply, outcome, bool(result.alerts_raised)


def _status_line(summary, lang: str) -> str:
    latest = summary.latest
    m = latest.grain_moisture_pct if latest else None
    when = ""
    if m is not None and latest.grain_moisture_measured_at:
        when = latest.grain_moisture_measured_at.astimezone(EAT).strftime("(%d/%m %H:%M) ")
    status = STATUS_TEXT[lang].get(summary.monitoring_status, STATUS_TEXT[lang][None])
    alerts = (
        _t("alerts_suffix", lang, n=summary.open_alert_count) if summary.open_alert_count else ""
    )
    return _t(
        "status_line",
        lang,
        code=summary.batch_code,
        moisture=f"{float(m):.1f}%" if m is not None else "--",
        when=when,
        status=status,
        alerts=alerts,
    )


def _cmd_status(db: Session, user: User, cmd: Command, lang: str):
    if cmd.args:
        batch = _batch_by_code(db, user, cmd.args[0])
        if batch is None:
            return _t("unknown_batch", lang, code=cmd.args[0][:20]), "unknown_batch"
        batches = [batch]
    else:
        batches = _owned_batches(db, user)
        if not batches:
            return _t("no_batches", lang), "no_batches"
    shown = batches[:3]
    lines = [_status_line(s, lang) for s in build_summaries(db, shown)]
    reply = "; ".join(lines)
    if len(batches) > len(shown):
        reply += _t("more", lang, n=len(batches) - len(shown))
    return reply, "status"


def _cmd_ack(db: Session, user: User, cmd: Command, lang: str, msg: Inbound, when: datetime):
    q = select(Alert).where(Alert.owner_id == user.id, Alert.status == AlertStatus.OPEN)
    if cmd.args:
        batch = _batch_by_code(db, user, cmd.args[0])
        if batch is None:
            return _t("unknown_batch", lang, code=cmd.args[0][:20]), "unknown_batch"
        q = q.where(Alert.batch_id == batch.id)
    alerts = db.scalars(q.order_by(Alert.first_triggered_at)).all()
    if not alerts:
        return _t("nothing_to_ack", lang), "nothing_to_ack"
    codes: list[str] = []
    for alert in alerts:
        # Idempotent per inbound message and alert, like an offline action from the app.
        action_id = uuid.uuid5(
            uuid.NAMESPACE_URL, f"sms:{msg.provider}:{msg.message_id}:{alert.id}"
        )
        client = alert_service.ClientAction(action_id=action_id, recorded_at=when)
        alert_service.acknowledge(db, alert, user, "SMS", client)
        if alert.batch_id:
            b = db.get(GrainBatch, alert.batch_id)
            if b and b.batch_code not in codes:
                codes.append(b.batch_code)
    db.commit()
    return _t("acked", lang, n=len(alerts), codes=", ".join(codes) or "-"), "acknowledged"


# ---- entry point -------------------------------------------------------------------------


def _received_at(msg: Inbound, now: datetime) -> datetime:
    t = msg.received_at
    if t is None:
        return now
    if t.tzinfo is None:
        t = t.replace(tzinfo=UTC)
    return t if now - timedelta(days=1) <= t <= now + timedelta(minutes=1) else now


def _previous(db: Session, msg: Inbound) -> SmsMessage | None:
    return db.scalar(
        select(SmsMessage).where(
            SmsMessage.direction == "IN",
            SmsMessage.provider == msg.provider,
            SmsMessage.provider_message_id == msg.message_id,
        )
    )


def _reply_of(db: Session, inbound: SmsMessage) -> SmsMessage | None:
    return db.scalar(select(SmsMessage).where(SmsMessage.in_reply_to_id == inbound.id))


def handle_inbound(db: Session, msg: Inbound) -> Outcome:
    """Process one inbound SMS. Commits. Replays of the same provider message id return
    the original reply without acting or replying twice."""
    s = get_settings()
    now = datetime.now(UTC)
    previous = _previous(db, msg)
    if previous is not None:
        reply = _reply_of(db, previous)
        return Outcome("duplicate", reply.body if reply else None, previous.outcome)

    phone = normalize_sender(msg.sender)
    hashed = phone_hash(phone)
    recent = db.scalar(
        select(func.count())
        .select_from(SmsMessage)
        .where(
            SmsMessage.direction == "IN",
            SmsMessage.phone_hash == hashed,
            SmsMessage.created_at >= now - timedelta(hours=1),
        )
    )
    user = _find_user(db, phone)
    cmd = parse(msg.text)
    row = SmsMessage(
        direction="IN",
        provider=msg.provider,
        provider_message_id=msg.message_id,
        phone_hash=hashed,
        phone_masked=notifications.mask_phone(phone),
        user_id=user.id if user else None,
        body=(msg.text or "")[:MAX_BODY],
        command=cmd.kind if cmd else None,
        status="PROCESSED",
        created_at=now,
    )
    try:
        with db.begin_nested():
            db.add(row)
    except IntegrityError:
        db.rollback()
        return Outcome("duplicate")

    if user is None:
        row.status, row.outcome = "IGNORED", "unknown_number"
        db.commit()
        log.info("sms_inbound_unknown_number", provider=msg.provider)
        return Outcome("ignored", outcome="unknown_number")
    if recent >= s.sms_inbound_max_per_hour:
        row.status, row.outcome = "IGNORED", "rate_limited"
        db.commit()
        log.warning("sms_inbound_rate_limited", user_id=str(user.id))
        return Outcome("ignored", outcome="rate_limited")
    db.commit()  # the inbound message is recorded even if the command fails below

    lang = (cmd.lang if cmd and cmd.kind != "help" else None) or user.preferred_language.value
    when = _received_at(msg, now)
    alerts_raised = False
    if cmd is None or cmd.kind == "help":
        reply, outcome = _t("help", lang), "help"
    elif cmd.kind == "dry":
        reply, outcome, alerts_raised = _cmd_dry(db, user, cmd, lang, msg, when)
    elif cmd.kind == "status":
        reply, outcome = _cmd_status(db, user, cmd, lang)
    else:
        reply, outcome = _cmd_ack(db, user, cmd, lang, msg, when)

    reply = _ascii(reply)
    row.outcome = outcome
    out = SmsMessage(
        direction="OUT",
        provider=s.sms_provider,
        phone_hash=hashed,
        phone_masked=row.phone_masked,
        user_id=user.id,
        in_reply_to_id=row.id,
        body=reply,
        command=row.command,
        outcome=outcome,
        status="PENDING" if notifications.sms_available() else "NOT_SENT",
        error=None if notifications.sms_available() else "provider_disabled",
        created_at=datetime.now(UTC),
    )
    db.add(out)
    db.commit()
    log.info("sms_inbound_processed", command=row.command, outcome=outcome)
    return Outcome("processed", reply, outcome, alerts_raised, out.id)


def send_pending_replies(db: Session, sender=notifications._send, limit: int = 50) -> dict:
    """Send queued replies through the outbound SMS provider (one attempt each)."""
    s = get_settings()
    rows = db.scalars(
        select(SmsMessage)
        .where(SmsMessage.direction == "OUT", SmsMessage.status == "PENDING")
        .order_by(SmsMessage.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    sent = failed = 0
    for row in rows:
        user = db.get(User, row.user_id) if row.user_id else None
        if not user or not user.phone:
            row.status, row.error = "FAILED", "no_phone"
            failed += 1
            continue
        params = split_params(row.body, s.sms_param_max_len)
        try:
            result = sender(
                row.provider,
                user.phone,
                params,
                s.huawei_sms_reply_template_id or None,
                text=row.body,
            )
        except Exception as exc:  # noqa: BLE001 - provider/network failure
            result = SmsResult(False, code="network", description=str(exc)[:200])
        if result.ok:
            row.status, row.sent_at, row.error = "SENT", datetime.now(UTC), None
            sent += 1
        else:
            row.status = "FAILED"
            row.error = f"{result.code}: {result.description or ''}".strip()
            failed += 1
            log.warning("sms_reply_failed", sms_id=str(row.id), code=result.code)
    db.commit()
    return {"sent": sent, "failed": failed}


def send_replies_in_background() -> None:
    from app.db.session import SessionLocal

    try:
        with SessionLocal() as db:
            send_pending_replies(db)
            notifications.dispatch_pending(db)
    except Exception:  # noqa: BLE001
        log.exception("sms_reply_dispatch_failed")
