"""Inbound SMS webhooks (two-way SMS for basic phones). Off unless KS_SMS_INBOUND_ENABLED.

Two adapters feed one provider-neutral command handler (app/services/sms_commands.py):

* POST /sms/inbound           generic webhook for a local SMS aggregator or gateway.
  JSON {"id", "from", "text", "received_at"?}, signed with
  X-KS-Timestamp: <unix seconds> and
  X-KS-Signature: sha256=<hex HMAC-SHA256(KS_SMS_INBOUND_SECRET, "<timestamp>.<raw body>")>.
  The reply is returned in the response (for gateways that deliver it themselves) and is
  also sent through the outbound provider (KS_SMS_PROVIDER) when one is configured.

* POST /sms/inbound/huawei?token=<KS_SMS_INBOUND_SECRET>
  Huawei Cloud Message & SMS uplink ("SMS reply receiving") callback, form-encoded fields
  smsMsgId, from, to, body, createTime, as documented for the Chinese-mainland service.
  Huawei's international SMS has no inbound (uplink) support, so in Tanzania inbound SMS
  needs a local aggregator on the generic webhook. STATUS: built from the documentation,
  not yet verified against a live Huawei application.

* POST /sms/inbound/africastalking?token=<KS_SMS_INBOUND_SECRET>
  Africa's Talking "Incoming messages" callback for a Tanzanian two-way shortcode:
  form-encoded fields from, to, text, id, date (and linkId). Africa's Talking does not sign
  callbacks, so the secret token in the URL authenticates them. Replies go out through
  KS_SMS_PROVIDER (set it to "africastalking" so farmers get them from the same shortcode).
  STATUS: built from Africa's Talking documentation and examples, tested with simulated
  callbacks only.
"""

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime
from urllib.parse import parse_qs

from fastapi import APIRouter, BackgroundTasks, Request

from app.api.deps import DbSession
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.rate_limit import enforce
from app.core.security import constant_time_equals
from app.services import sms_commands

router = APIRouter(prefix="/sms", tags=["sms"])
MAX_SKEW_S = 300
MAX_BODY_BYTES = 8 * 1024


def _enabled() -> None:
    s = get_settings()
    if not s.sms_inbound_enabled or not s.sms_inbound_secret:
        raise AppError(404, "sms_inbound_disabled", "Inbound SMS is not enabled")


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


async def _raw(request: Request) -> bytes:
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise AppError(413, "too_large", "Request body too large")
    return raw


def _bad_signature() -> AppError:
    return AppError(401, "bad_signature", "Missing or invalid signature")


def _schedule(background: BackgroundTasks, outcome: sms_commands.Outcome) -> None:
    if outcome.status == "processed":
        background.add_task(sms_commands.send_replies_in_background)


@router.post("/inbound")
async def inbound_generic(request: Request, db: DbSession, background: BackgroundTasks):
    _enabled()
    s = get_settings()
    enforce(request, "sms", s.rate_limit_telemetry_per_minute)
    raw = await _raw(request)
    ts = request.headers.get("X-KS-Timestamp", "")
    sig = request.headers.get("X-KS-Signature", "")
    if not ts.isdigit() or abs(time.time() - int(ts)) > MAX_SKEW_S:
        raise _bad_signature()
    expected = hmac.new(
        s.sms_inbound_secret.encode(), ts.encode() + b"." + raw, hashlib.sha256
    ).hexdigest()
    if not constant_time_equals(sig.removeprefix("sha256="), expected):
        raise _bad_signature()
    try:
        data = json.loads(raw)
        msg = sms_commands.Inbound(
            provider="generic",
            message_id=str(data["id"])[:128],
            sender=str(data["from"]),
            text=str(data.get("text") or ""),
            received_at=_parse_time(data.get("received_at")),
        )
    except (ValueError, KeyError, TypeError) as exc:
        raise AppError(422, "invalid_payload", "Expected JSON with id, from and text") from exc
    outcome = sms_commands.handle_inbound(db, msg)
    _schedule(background, outcome)
    return {"status": outcome.status, "outcome": outcome.outcome, "reply": outcome.reply}


async def _token_form(request: Request) -> dict[str, str]:
    """Callback authenticated by the secret token in its URL, with a form-encoded body."""
    _enabled()
    s = get_settings()
    enforce(request, "sms", s.rate_limit_telemetry_per_minute)
    token = request.query_params.get("token", "")
    if not constant_time_equals(token, s.sms_inbound_secret):
        raise AppError(401, "bad_token", "Invalid callback token")
    raw = (await _raw(request)).decode("utf-8", "replace")
    return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}


@router.post("/inbound/africastalking")
async def inbound_africastalking(request: Request, db: DbSession, background: BackgroundTasks):
    form = await _token_form(request)
    if not form.get("id") or not form.get("from"):
        raise AppError(422, "invalid_payload", "id and from are required")
    msg = sms_commands.Inbound(
        provider="africastalking",
        message_id=form["id"][:128],
        sender=form["from"],
        text=form.get("text", ""),
        received_at=_parse_time(form.get("date")),
    )
    outcome = sms_commands.handle_inbound(db, msg)
    _schedule(background, outcome)
    return {"status": outcome.status}


@router.post("/inbound/huawei")
async def inbound_huawei(request: Request, db: DbSession, background: BackgroundTasks):
    form = await _token_form(request)
    if not form.get("smsMsgId") or not form.get("from"):
        raise AppError(422, "invalid_payload", "smsMsgId and from are required")
    msg = sms_commands.Inbound(
        provider="huawei",
        message_id=form["smsMsgId"][:128],
        sender=form["from"],
        text=form.get("body", ""),
        received_at=_parse_time(form.get("createTime")),
    )
    outcome = sms_commands.handle_inbound(db, msg)
    _schedule(background, outcome)
    # Huawei ignores the response body; this is the documented acknowledgement.
    return {"returnCode": 0, "returnCodeDesc": "Success"}
