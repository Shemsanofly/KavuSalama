"""Critical-alert SMS via Huawei Cloud Message & SMS (mocked transport; no real SMS sent)."""

import base64
import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs

import httpx
import pytest
from conftest import new_client, now_iso, send

from app.core.config import get_settings
from app.integrations.huawei_sms.client import (
    AUTHORIZATION,
    HuaweiSmsClient,
    password_digest,
    wsse_header,
)
from app.jobs.monitor import run_checks
from app.models import Notification
from app.services import notifications

# ------------------------------------------------------------------ Huawei client


def test_password_digest_is_base64_of_hex_sha256():
    nonce, created, secret = "66C92B11FF8A425FB8D4CCFE0ED9ED1F", "2026-12-03T08:00:00Z", "s3cret"
    digest = password_digest(nonce, created, secret)
    assert (
        base64.b64decode(digest).decode()
        == hashlib.sha256((nonce + created + secret).encode()).hexdigest()
    )


def test_wsse_header_format():
    header = wsse_header("APPKEY", "secret", nonce="abc123", created="2026-12-03T08:00:00Z")
    assert re.fullmatch(
        r'UsernameToken Username="APPKEY",PasswordDigest="[A-Za-z0-9+/=]+",'
        r'Nonce="abc123",Created="2026-12-03T08:00:00Z"',
        header,
    )
    assert AUTHORIZATION == 'WSSE realm="SDP",profile="UsernameToken",type="Appkey"'


def _client(handler):
    return HuaweiSmsClient(
        access_url="https://smsapi.ap-southeast-1.myhuaweicloud.com:443/",
        app_key="AK",
        app_secret="SK",
        sender="kavusalama01",
        template_id="tpl123",
        transport=httpx.MockTransport(handler),
    )


def test_client_sends_documented_request():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["form"] = parse_qs(request.content.decode())
        return httpx.Response(
            200,
            json={
                "code": "000000",
                "description": "Success",
                "result": [{"originTo": "+255712345678", "smsMsgId": "msg-1", "status": "000000"}],
            },
        )

    result = _client(handler).send("+255712345678", ["Kifaa hakipo mtandaoni", "MZ-1", "Kagua"])
    assert result.ok and result.message_id == "msg-1"
    # httpx drops the default :443 port; the request goes to the same address
    assert seen["url"] == "https://smsapi.ap-southeast-1.myhuaweicloud.com/sms/batchSendSms/v1"
    assert seen["headers"]["content-type"] == "application/x-www-form-urlencoded"
    assert seen["headers"]["authorization"] == AUTHORIZATION
    assert seen["headers"]["x-wsse"].startswith('UsernameToken Username="AK",PasswordDigest="')
    form = seen["form"]
    assert form["from"] == ["kavusalama01"] and form["to"] == ["+255712345678"]
    assert form["templateId"] == ["tpl123"]
    assert json.loads(form["templateParas"][0]) == ["Kifaa hakipo mtandaoni", "MZ-1", "Kagua"]


def test_client_reports_errors():
    per_recipient = _client(
        lambda r: httpx.Response(
            200,
            json={
                "code": "000000",
                "description": "Success",
                "result": [{"smsMsgId": "x", "status": "E200015"}],
            },
        )
    ).send("+255700000000", ["a"])
    assert not per_recipient.ok and per_recipient.code == "E200015"
    auth = _client(
        lambda r: httpx.Response(
            401, json={"code": "E000101", "description": "Authentication failed"}
        )
    ).send("+255700000000", ["a"])
    assert not auth.ok and auth.code == "E000101"
    html = _client(lambda r: httpx.Response(502, text="<html>")).send("+255700000000", ["a"])
    assert not html.ok and html.code == "http_502"


def test_mask_phone():
    assert notifications.mask_phone("+255712345678") == "+2557*****678"


# ------------------------------------------------------------------ queueing + dispatch


@pytest.fixture
def sms_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "sms_provider", "console")
    monkeypatch.setattr(s, "sms_min_severity", "CRITICAL")
    return s


def _opt_in(farmer_client, sms=True):
    r = farmer_client.patch(
        "/api/v1/auth/me", json={"phone": "0712 345 678", "notification_preferences": {"sms": sms}}
    )
    assert r.status_code == 200


def _go_offline(db):
    return run_checks(db, now=datetime.now(UTC) + timedelta(hours=4))


def test_critical_alert_sends_one_sms(sms_on, monitored_batch, farmer_client, db):
    _opt_in(farmer_client)
    send(monitored_batch["key"], monitored_batch["device"]["device_code"], temperature_c=25)
    _go_offline(db)  # DEVICE_OFFLINE is CRITICAL
    rows = db.query(Notification).all()
    assert [(r.status, r.recipient_masked) for r in rows] == [("PENDING", "+2557*****678")]
    assert rows[0].params[0] == "Kifaa hakipo mtandaoni"  # farmer's language (Kiswahili)

    assert notifications.dispatch_pending(db) == {"sent": 1, "failed": 0}
    db.expire_all()
    assert db.query(Notification).one().status == "SENT"
    alert = next(
        a
        for a in farmer_client.get("/api/v1/alerts").json()["items"]
        if a["rule_code"] == "DEVICE_OFFLINE"
    )
    detail = farmer_client.get(f"/api/v1/alerts/{alert['id']}").json()
    assert detail["notifications"][0]["status"] == "SENT"
    assert detail["notifications"][0]["recipient_masked"] == "+2557*****678"
    # A repeat of the same open alert never sends again.
    _go_offline(db)
    assert db.query(Notification).count() == 1


def test_warnings_not_sent_unless_configured(
    sms_on, monitored_batch, farmer_client, db, monkeypatch
):
    _opt_in(farmer_client)
    send(monitored_batch["key"], monitored_batch["device"]["device_code"], grain_moisture_pct=16)
    assert db.query(Notification).count() == 0  # WARNING < CRITICAL
    monkeypatch.setattr(sms_on, "sms_min_severity", "WARNING")
    b = monitored_batch["batch"]
    r = farmer_client.post(
        f"/api/v1/batches/{b['id']}/measurements/manual",
        # newer than the device's reading, so moisture is re-evaluated
        json={"measured_at": now_iso(1), "samples": [12.6, 13.0, 15.4]},
    )
    assert r.status_code == 201
    assert "MOISTURE_UNEVEN" in [e["rule_code"] for e in r.json()["evaluations"]]
    # Queued with the alert and already sent by the request's background dispatch.
    assert [n.status for n in db.query(Notification).all()] == ["SENT"]


def test_opted_out_is_recorded_as_skipped(sms_on, monitored_batch, farmer_client, db):
    _opt_in(farmer_client, sms=False)
    send(monitored_batch["key"], monitored_batch["device"]["device_code"], temperature_c=25)
    _go_offline(db)
    row = db.query(Notification).one()
    assert (row.status, row.error) == ("SKIPPED", "opted_out")


def test_network_failures_retry_then_fail(sms_on, monitored_batch, farmer_client, db):
    _opt_in(farmer_client)
    send(monitored_batch["key"], monitored_batch["device"]["device_code"], temperature_c=25)
    _go_offline(db)

    def broken(*_):
        raise httpx.ConnectError("unreachable")

    for expected in ("PENDING", "PENDING", "FAILED"):
        notifications.dispatch_pending(db, sender=broken)
        db.expire_all()
        assert db.query(Notification).one().status == expected


def test_disabled_by_default(monitored_batch, farmer_client, db):
    _opt_in(farmer_client)
    send(monitored_batch["key"], monitored_batch["device"]["device_code"], temperature_c=25)
    _go_offline(db)
    assert db.query(Notification).count() == 0
    channels = farmer_client.get("/api/v1/notifications/channels").json()
    assert channels["sms"]["available"] is False


def test_channels_endpoint_reports_sms(sms_on, farmer_client):
    body = farmer_client.get("/api/v1/notifications/channels").json()
    assert body["sms"] == {"available": True, "provider": "console", "min_severity": "CRITICAL"}
    assert new_client().get("/api/v1/notifications/channels").status_code == 401
