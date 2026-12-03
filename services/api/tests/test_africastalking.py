"""Africa's Talking: Tanzanian two-way shortcode (mocked transport; no real SMS sent)."""

import uuid
from urllib.parse import parse_qs

import httpx
import pytest
from conftest import create_batch, new_client, register
from sqlalchemy import select

from app.core.config import get_settings
from app.integrations.africastalking.client import (
    LIVE_URL,
    SANDBOX_URL,
    AfricasTalkingClient,
)
from app.integrations.huawei_sms.client import SmsResult
from app.models import SmsMessage
from app.services import notifications, sms_commands

SECRET = "test-inbound-secret-0123456789"
PHONE = "+255712345678"
SHORTCODE = "15678"


# ---- outbound client -----------------------------------------------------------------------


def _client(handler, **kw):
    return AfricasTalkingClient(
        username="kavusalama",
        api_key="AT-KEY",
        sender=SHORTCODE,
        transport=httpx.MockTransport(handler),
        **kw,
    )


def test_client_sends_documented_request():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["form"] = parse_qs(request.content.decode())
        return httpx.Response(
            201,
            json={
                "SMSMessageData": {
                    "Message": "Sent to 1/1 Total Cost: TZS 20.0000",
                    "Recipients": [
                        {
                            "statusCode": 101,
                            "number": PHONE,
                            "status": "Success",
                            "cost": "TZS 20.0000",
                            "messageId": "ATXid_1",
                        }
                    ],
                }
            },
        )

    result = _client(handler).send(PHONE, "MZ-1: unyevu 13.2%")
    assert result.ok and result.message_id == "ATXid_1"
    assert seen["url"] == LIVE_URL
    assert seen["headers"]["apikey"] == "AT-KEY"
    assert seen["headers"]["content-type"] == "application/x-www-form-urlencoded"
    assert seen["form"] == {
        "username": ["kavusalama"],
        "to": [PHONE],
        "message": ["MZ-1: unyevu 13.2%"],
        "from": [SHORTCODE],
    }


def test_client_reports_rejected_recipient_and_uses_sandbox():
    def handler(request: httpx.Request):
        assert str(request.url) == SANDBOX_URL
        return httpx.Response(
            201,
            json={
                "SMSMessageData": {
                    "Message": "Sent to 0/1",
                    "Recipients": [
                        {"statusCode": 403, "number": PHONE, "status": "InvalidPhoneNumber"}
                    ],
                }
            },
        )

    result = _client(handler, sandbox=True).send(PHONE, "x")
    assert not result.ok and result.code == "403" and result.description == "InvalidPhoneNumber"


def test_client_handles_non_json_error():
    result = _client(lambda r: httpx.Response(401, text="The supplied API key is invalid")).send(
        PHONE, "x"
    )
    assert not result.ok and result.code == "http_401"


def test_alert_text_for_plain_text_providers():
    assert notifications.alert_text(["Unyevu juu", "MZ-1", "Endelea kukausha"]) == (
        "KavuSalama: Unyevu juu (MZ-1). Endelea kukausha"
    )


# ---- inbound callback ----------------------------------------------------------------------


@pytest.fixture
def at_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "sms_inbound_enabled", True)
    monkeypatch.setattr(s, "sms_inbound_secret", SECRET)
    monkeypatch.setattr(s, "sms_inbound_keyword", "KAVUSALAMA")
    monkeypatch.setattr(s, "sms_provider", "console")
    return s


@pytest.fixture
def farmer():
    c = new_client()
    c.user = register(c, phone="0712345678")
    return c


def _callback(text: str, msg_id: str | None = None, token: str = SECRET, sender: str = PHONE):
    form = {
        "from": sender,
        "to": SHORTCODE,
        "text": text,
        "id": msg_id or f"ATXid_{uuid.uuid4().hex[:10]}",
        "date": "2026-12-03 08:00:00",
        "linkId": "",
    }
    return new_client().post(f"/api/v1/sms/inbound/africastalking?token={token}", data=form)


def test_callback_requires_token_and_enabled_inbound(at_on, monkeypatch):
    assert _callback("HALI", token="wrong").status_code == 401
    assert new_client().post("/api/v1/sms/inbound/africastalking", data={}).status_code == 401
    monkeypatch.setattr(at_on, "sms_inbound_enabled", False)
    assert _callback("HALI").status_code == 404


def test_callback_validates_fields(at_on):
    r = new_client().post(
        f"/api/v1/sms/inbound/africastalking?token={SECRET}", data={"text": "HALI"}
    )
    assert r.status_code == 422


def test_shortcode_keyword_reading_is_stored(at_on, farmer, db):
    batch = create_batch(farmer)
    r = _callback(f"KAVUSALAMA KAVU {batch['batch_code']} 13.1", msg_id="ATXid_reading")
    assert r.status_code == 200 and r.json() == {"status": "processed"}
    measurements = farmer.get(f"/api/v1/batches/{batch['id']}/measurements").json()["items"]
    assert measurements[0]["grain_moisture_pct"] == "13.10" and measurements[0]["note"] == "SMS"
    row = db.scalar(select(SmsMessage).where(SmsMessage.provider_message_id == "ATXid_reading"))
    assert row.provider == "africastalking" and row.outcome == "MOISTURE_CRITERION_MET"
    # Africa's Talking retries a callback it thinks failed: no second reading.
    assert _callback("KAVUSALAMA KAVU 13.1", msg_id="ATXid_reading").json() == {
        "status": "duplicate"
    }
    assert len(farmer.get(f"/api/v1/batches/{batch['id']}/measurements").json()["items"]) == 1


def test_replies_come_back_through_africastalking(at_on, farmer, monkeypatch, db):
    monkeypatch.setattr(at_on, "sms_provider", "africastalking")
    sent = []

    class FakeAT:
        def send(self, to, message):
            sent.append((to, message))
            return SmsResult(True, message_id="ATXid_out")

    monkeypatch.setattr(notifications, "_africastalking_client", lambda: FakeAT())
    create_batch(farmer)
    _callback("KAVUSALAMA HALI")
    assert len(sent) == 1 and sent[0][0] == PHONE
    assert sent[0][1].endswith(" - Pima unyevu")  # the whole reply, as one plain-text SMS
    reply = db.scalar(select(SmsMessage).where(SmsMessage.direction == "OUT"))
    assert reply.provider == "africastalking" and reply.status == "SENT"


def test_keyword_that_equals_a_command(monkeypatch):
    monkeypatch.setattr(get_settings(), "sms_inbound_keyword", "KAVU")
    assert sms_commands.parse("KAVU KAVU MZ-1 13").args == ["MZ-1", "13"]
    assert sms_commands.parse("KAVU MZ-1 13").args == ["MZ-1", "13"]
    assert sms_commands.parse("KAVU HALI").kind == "status"
    assert sms_commands.parse("KAVUSALAMA") is None  # keyword alone: the help reply
