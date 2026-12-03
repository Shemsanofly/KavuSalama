"""Two-way SMS for basic phones: signed inbound webhooks, command parsing, replies."""

import hashlib
import hmac
import json
import time
import uuid
from decimal import Decimal

import pytest
from conftest import create_batch, new_client, register
from sqlalchemy import select

from app.core.config import get_settings
from app.integrations.huawei_sms.client import SmsResult
from app.models import Measurement, SmsMessage
from app.services import sms_commands

SECRET = "test-inbound-secret-0123456789"
PHONE = "+255712345678"


@pytest.fixture
def inbound_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "sms_inbound_enabled", True)
    monkeypatch.setattr(s, "sms_inbound_secret", SECRET)
    monkeypatch.setattr(s, "sms_inbound_number", "+255700000111")
    monkeypatch.setattr(s, "sms_provider", "console")
    return s


@pytest.fixture
def sms_farmer():
    c = new_client()
    c.user = register(c, phone="0712 345 678")  # stored as +255712345678
    return c


def _signed(body: dict, secret: str = SECRET, ts: int | None = None):
    raw = json.dumps(body).encode()
    ts = str(ts if ts is not None else int(time.time()))
    sig = hmac.new(secret.encode(), ts.encode() + b"." + raw, hashlib.sha256).hexdigest()
    headers = {
        "X-KS-Timestamp": ts,
        "X-KS-Signature": f"sha256={sig}",
        "Content-Type": "application/json",
    }
    return raw, headers


def text(message: str, sender: str = "255712345678", msg_id: str | None = None):
    body = {"id": msg_id or uuid.uuid4().hex, "from": sender, "text": message}
    raw, headers = _signed(body)
    return new_client().post("/api/v1/sms/inbound", content=raw, headers=headers)


# ---- parsing -----------------------------------------------------------------------------


def test_parser_handles_languages_prefix_and_decimal_comma():
    cmd = sms_commands.parse("ks kavu mz-1 13,5 14.0%")
    assert cmd.kind == "dry" and cmd.lang == "sw" and cmd.args == ["mz-1", "13.5", "14.0%"]
    assert sms_commands.parse("STATUS").lang == "en"
    assert sms_commands.parse("Sawa MZ-1").kind == "ack"
    assert sms_commands.parse("habari") is None
    assert sms_commands.normalize_sender("0712 345 678") == PHONE
    assert sms_commands.normalize_sender("00255712345678") == PHONE
    assert sms_commands.normalize_sender("255712345678") == PHONE


def test_reply_is_split_over_template_variables_on_word_boundaries():
    reply = "MZ-1: unyevu 15.0% uko juu ya kigezo 13.5%. Endelea kukausha, kisha pima tena."
    parts = sms_commands.split_params(reply, 30)
    assert len(parts) == 3 and all(len(p) <= 30 for p in parts)
    assert "".join(parts) == reply[: len("".join(parts))]


# ---- webhook security ----------------------------------------------------------------------


def test_inbound_is_off_by_default():
    raw, headers = _signed({"id": "1", "from": PHONE, "text": "HALI"})
    assert new_client().post("/api/v1/sms/inbound", content=raw, headers=headers).status_code == 404


def test_signature_and_timestamp_are_required(inbound_on):
    body = {"id": "1", "from": PHONE, "text": "HALI"}
    raw, headers = _signed(body, secret="wrong-secret-wrong-secret-000")
    assert new_client().post("/api/v1/sms/inbound", content=raw, headers=headers).status_code == 401
    raw, headers = _signed(body, ts=int(time.time()) - 3600)  # replayed an hour later
    assert new_client().post("/api/v1/sms/inbound", content=raw, headers=headers).status_code == 401
    r = new_client().post(
        "/api/v1/sms/inbound", content=raw, headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 401


def test_unknown_number_gets_no_reply(inbound_on, db):
    r = text("HALI", sender="+255799999999")
    assert r.status_code == 200
    assert r.json() == {"status": "ignored", "outcome": "unknown_number", "reply": None}
    assert db.scalar(select(SmsMessage).where(SmsMessage.direction == "OUT")) is None
    row = db.scalar(select(SmsMessage))
    assert "799999999" not in row.phone_hash and row.phone_masked.endswith("999")


# ---- commands ------------------------------------------------------------------------------


def test_readings_by_sms_are_stored_and_answered_with_cautious_advice(inbound_on, sms_farmer, db):
    batch = create_batch(sms_farmer)
    code = batch["batch_code"]
    r = text(f"KAVU {code} 13.0 13.2 13.4")
    body = r.json()
    assert body["status"] == "processed" and body["outcome"] == "MOISTURE_CRITERION_MET"
    assert body["reply"].startswith(f"{code}: unyevu 13.2% (wastani wa 3) umefikia kigezo 13.5%")
    assert "Si uthibitisho wa usalama" in body["reply"]  # never "safe"

    m = db.scalar(select(Measurement).where(Measurement.batch_id == uuid.UUID(batch["id"])))
    assert m.grain_moisture_pct == Decimal("13.20") and m.note == "SMS"
    assert m.raw_payload["sms"]["samples"] == ["13.0", "13.2", "13.4"]

    # English keyword -> English reply; single wet reading raises the usual alert.
    body = text(f"DRY {code.lower()} 15").json()
    assert body["outcome"] == "MOISTURE_ABOVE_CRITERION"
    assert body["reply"] == (
        f"{code}: moisture 15.0% is above the 13.5% criterion. Continue drying, then measure again."
    )
    alerts = sms_farmer.get("/api/v1/alerts").json()["items"]
    assert [a["rule_code"] for a in alerts] == ["MOISTURE_ABOVE_CRITERION"]


def test_single_active_batch_needs_no_code_and_uneven_samples_are_flagged(inbound_on, sms_farmer):
    batch = create_batch(sms_farmer)
    reply = text("KAVU 12.0 13.0 16.0").json()["reply"]
    assert reply.startswith(f"{batch['batch_code']}: unyevu 13.67% (wastani wa 3)")
    assert "Sampuli zinatofautiana (12.0-16.0%)" in reply


def test_replayed_message_is_not_processed_twice(inbound_on, sms_farmer, db):
    create_batch(sms_farmer)
    first = text("KAVU 14.5", msg_id="aggregator-77").json()
    again = text("KAVU 14.5", msg_id="aggregator-77").json()
    assert again["status"] == "duplicate" and again["reply"] == first["reply"]
    assert len(db.scalars(select(Measurement)).all()) == 1
    assert len(db.scalars(select(SmsMessage).where(SmsMessage.direction == "OUT")).all()) == 1


def test_status_and_acknowledge(inbound_on, sms_farmer):
    batch = create_batch(sms_farmer)
    code = batch["batch_code"]
    assert text("HALI").json()["reply"] == f"{code}: unyevu -- - Pima unyevu"
    text(f"KAVU {code} 16.0")
    reply = text(f"HALI {code}").json()["reply"]
    assert reply.startswith(f"{code}: unyevu 16.0% (") and "ENDELEA KUKAUSHA, tahadhari 1" in reply

    body = text(f"SAWA {code}").json()
    assert body["outcome"] == "acknowledged" and body["reply"].startswith(
        "Tahadhari 1 zimepokelewa"
    )
    alert = sms_farmer.get("/api/v1/alerts").json()["items"][0]
    assert alert["status"] == "ACKNOWLEDGED"
    assert text("OK").json()["reply"] == "No new alerts to acknowledge."


def test_errors_are_explained(inbound_on, sms_farmer):
    assert text("KAVU 13.2").json()["outcome"] == "no_batches"
    a = create_batch(sms_farmer)
    b = create_batch(sms_farmer)
    which = text("KAVU 13.2").json()
    assert which["outcome"] == "which_batch" and a["batch_code"] in which["reply"]
    assert b["batch_code"] in which["reply"]
    assert text("KAVU XX-999 13").json()["outcome"] == "unknown_batch"
    assert text(f"KAVU {a['batch_code']} abc").json()["outcome"] == "bad_values"
    assert text("habari").json()["outcome"] == "help"
    invalid = text(f"KAVU {a['batch_code']} 55").json()
    assert invalid["outcome"] == "MOISTURE_INVALID"


def test_rate_limit_per_number(inbound_on, sms_farmer, monkeypatch):
    monkeypatch.setattr(inbound_on, "sms_inbound_max_per_hour", 2)
    assert text("HALI").json()["status"] == "processed"
    assert text("HALI").json()["status"] == "processed"
    assert text("HALI").json() == {"status": "ignored", "outcome": "rate_limited", "reply": None}


# ---- replies -------------------------------------------------------------------------------


def test_replies_are_sent_through_the_outbound_provider(inbound_on, sms_farmer, db, monkeypatch):
    monkeypatch.setattr(inbound_on, "huawei_sms_reply_template_id", "tpl-reply")
    create_batch(sms_farmer)
    text("MSAADA")
    sent = []

    def fake(provider, phone, params, template_id=None, text=None):
        sent.append((provider, phone, params, template_id))
        return SmsResult(True, message_id="m-1")

    # The background task already sent it via the console provider; queue a fresh one.
    db.add(
        SmsMessage(
            direction="OUT",
            provider="huawei",
            phone_hash="x",
            user_id=uuid.UUID(sms_farmer.user["id"]),
            body="KavuSalama: test reply",
            status="PENDING",
        )
    )
    db.commit()
    assert sms_commands.send_pending_replies(db, sender=fake) == {"sent": 1, "failed": 0}
    assert sent == [("huawei", PHONE, ["KavuSalama: test reply", "", ""], "tpl-reply")]
    help_reply = db.scalar(
        select(SmsMessage).where(SmsMessage.direction == "OUT", SmsMessage.command == "help")
    )
    assert help_reply.status == "SENT"  # sent by the console provider in the background


# ---- Huawei uplink adapter -----------------------------------------------------------------


def test_huawei_uplink_callback(inbound_on, sms_farmer):
    batch = create_batch(sms_farmer)
    form = {
        "smsMsgId": "a1b2c3-uplink",
        "from": PHONE,
        "to": "10690000",
        "body": f"KAVU {batch['batch_code']} 13.1",
        "createTime": "2026-12-03T08:00:00Z",
    }
    c = new_client()
    assert c.post("/api/v1/sms/inbound/huawei?token=wrong", data=form).status_code == 401
    r = c.post(f"/api/v1/sms/inbound/huawei?token={SECRET}", data=form)
    assert r.status_code == 200 and r.json() == {"returnCode": 0, "returnCodeDesc": "Success"}
    measurements = sms_farmer.get(f"/api/v1/batches/{batch['id']}/measurements").json()
    assert measurements["items"][0]["note"] == "SMS"


def test_channels_advertise_sms_commands(inbound_on, sms_farmer):
    ch = sms_farmer.get("/api/v1/notifications/channels").json()
    assert ch["sms_commands"] == {"available": True, "number": "+255700000111"}
