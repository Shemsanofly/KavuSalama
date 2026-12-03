"""Offline-sync idempotency, Huawei IoTDA push adapter, periodic monitor, reports, admin."""

import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import assign, create_batch, new_client, now_iso, provision_device, send
from sqlalchemy import update

from app.core.security import iotda_signature
from app.integrations.huawei_iotda import adapter
from app.jobs.monitor import run_checks
from app.models import Device

# ------------------------------------------------------------------ offline sync


def test_offline_batch_creation_is_idempotent(farmer_client):
    client_id = str(uuid.uuid4())
    first = farmer_client.post(
        "/api/v1/batches",
        json={"id": client_id, "harvest_date": "2026-10-01", "storage_location": "Offline store"},
    )
    assert first.status_code == 201 and first.json()["id"] == client_id
    replay = farmer_client.post(
        "/api/v1/batches",
        json={"id": client_id, "harvest_date": "2026-10-01", "storage_location": "Offline store"},
    )
    assert replay.status_code == 200
    assert replay.json()["batch_code"] == first.json()["batch_code"]
    assert farmer_client.get("/api/v1/batches").json()["total"] == 1


def test_offline_batch_id_owned_by_someone_else_conflicts(farmer_client):
    client_id = str(uuid.uuid4())
    create_batch(farmer_client, id=client_id)
    other = new_client()
    from conftest import register

    register(other)
    r = other.post(
        "/api/v1/batches",
        json={"id": client_id, "harvest_date": "2026-10-01", "storage_location": "x store"},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "id_conflict"


def test_offline_manual_measurement_replay(farmer_client):
    b = create_batch(farmer_client)
    event_id = str(uuid.uuid4())
    body = {
        "event_id": event_id,
        "measured_at": now_iso(-30),
        "grain_moisture_pct": 15.4,
        "moisture_method": "calibrated_meter",
        "note": "Sampled 3 points",
    }
    url = f"/api/v1/batches/{b['id']}/measurements/manual"
    first = farmer_client.post(url, json=body)
    assert first.status_code == 201
    assert first.json()["evaluations"][0]["rule_code"] == "MOISTURE_ABOVE_CRITERION"
    replay = farmer_client.post(url, json=body)
    assert replay.status_code == 200 and replay.json()["status"] == "duplicate"
    items = farmer_client.get(f"{url.rsplit('/', 1)[0]}").json()["items"]
    assert len(items) == 1
    assert items[0]["source"] == "MANUAL" and items[0]["moisture_method"] == "calibrated_meter"
    assert farmer_client.get("/api/v1/alerts").json()["total"] == 1


def test_manual_measurement_on_closed_batch_conflicts(farmer_client):
    b = create_batch(farmer_client)
    farmer_client.patch(f"/api/v1/batches/{b['id']}", json={"status": "CLOSED"})
    r = farmer_client.post(
        f"/api/v1/batches/{b['id']}/measurements/manual",
        json={"measured_at": now_iso(), "grain_moisture_pct": 14},
    )
    assert r.status_code == 409


# ------------------------------------------------------------------ Huawei IoTDA


def test_documented_signature_vector():
    # Worked example from the Huawei IoTDA forwarding documentation.
    assert iotda_signature("aaaaaa", "1675654743514", "8b9b796d388d49bba43adaa53aaf5bc4") == (
        "2ff821fb8a976ede7d06434395ec8c25e4100bff8b3d12d8099ef7e30b58bd4c"
    )


def test_signature_verification_rules():
    token, ts, nonce = "TestIotdaToken1234", str(int(time.time() * 1000)), "abc123"
    good = {"timestamp": ts, "nonce": nonce, "signature": iotda_signature(token, ts, nonce)}
    adapter.verify_signature(token, good, 300)
    with pytest.raises(adapter.IoTDAAuthError):
        adapter.verify_signature(token, {**good, "signature": "0" * 64}, 300)
    with pytest.raises(adapter.IoTDAAuthError):
        adapter.verify_signature(token, {"nonce": nonce}, 300)
    old = str(int(time.time() * 1000) - 3_600_000)
    with pytest.raises(adapter.IoTDAAuthError):
        adapter.verify_signature(
            token,
            {"timestamp": old, "nonce": nonce, "signature": iotda_signature(token, old, nonce)},
            300,
        )


def _push_body(iotda_id: str, event_time: str, **props) -> dict:
    return {
        "resource": "device.property",
        "event": "report",
        "event_time": event_time,
        "notify_data": {
            "header": {"device_id": iotda_id, "product_id": "prod1", "node_id": "node1"},
            "body": {
                "services": [
                    {"service_id": "GrainMonitor", "properties": props, "event_time": event_time}
                ]
            },
        },
    }


def _signed_post(body: dict, token="TestIotdaToken1234"):
    ts, nonce = str(int(time.time() * 1000)), uuid.uuid4().hex
    return new_client().post(
        "/api/v1/integrations/huawei-iotda/push",
        content=json.dumps(body),
        headers={
            "Content-Type": "application/json",
            "timestamp": ts,
            "nonce": nonce,
            "signature": iotda_signature(token, ts, nonce),
        },
    )


def test_parse_event_time_formats():
    assert adapter.parse_event_time("20261119T073000Z") == datetime(2026, 11, 19, 7, 30, tzinfo=UTC)
    assert adapter.parse_event_time("2026-11-19T07:30:00.123Z").microsecond == 123000
    assert adapter.parse_event_time("garbage") is None


def test_iotda_push_end_to_end(farmer_client, admin_client):
    b = create_batch(farmer_client)
    creds = provision_device(
        admin_client, owner_id=farmer_client.user["id"], iotda_device_id="prod1_node1"
    )
    assign(admin_client, creds["device"]["id"], b["id"])
    event_time = (datetime.now(UTC) - timedelta(minutes=1)).strftime("%Y%m%dT%H%M%SZ")
    body = _push_body(
        "prod1_node1",
        event_time,
        temperature_c=29.5,
        relative_humidity_pct=71,
        grain_moisture_pct=15.8,
        moisture_source="device_probe",
        battery_pct=64,
    )
    r = _signed_post(body)
    assert r.status_code == 200, r.text
    assert r.json()["results"][0]["outcome"] == "stored"
    again = _signed_post(body)  # IoTDA retry / duplicate push
    assert again.json()["results"][0]["outcome"] == "duplicate"
    m = farmer_client.get(f"/api/v1/batches/{b['id']}/measurements").json()["items"]
    assert len(m) == 1 and m[0]["source"] == "IOTDA" and m[0]["is_simulated"] is False
    assert m[0]["moisture_method"] == "device_probe"


def test_iotda_push_rejections(farmer_client, admin_client):
    event_time = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    body = _push_body("unknown_dev", event_time, temperature_c=25)
    assert _signed_post(body, token="WrongToken000000").status_code == 401
    r = _signed_post(body)
    assert r.status_code == 200 and r.json() == {"outcome": "rejected", "reason": "unknown_device"}
    r = _signed_post({"resource": "device.status", "event": "update"})
    assert r.json()["reason"] == "invalid_payload"
    creds = provision_device(
        admin_client, owner_id=farmer_client.user["id"], iotda_device_id="prod1_node9"
    )
    r = _signed_post(_push_body("prod1_node9", event_time, temperature_c=25))
    assert r.json()["results"][0]["reason"] == "no_active_assignment"
    b = create_batch(farmer_client)
    assign(admin_client, creds["device"]["id"], b["id"])
    r = _signed_post(_push_body("prod1_node9", event_time, relative_humidity_pct=140))
    assert r.json()["results"][0]["reason"] == "invalid_values"


def test_iotda_disabled_returns_404(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "iotda_enabled", False)
    r = new_client().post("/api/v1/integrations/huawei-iotda/push", json={})
    assert r.status_code == 404


# ------------------------------------------------------------------ monitor job


def test_device_offline_and_stale_data_alerts(monitored_batch, farmer_client, db):
    d, b = monitored_batch["device"], monitored_batch["batch"]
    send(
        monitored_batch["key"],
        d["device_code"],
        temperature_c=25,
        relative_humidity_pct=60,
        grain_moisture_pct=13,
    )
    future = datetime.now(UTC) + timedelta(hours=4)
    summary = run_checks(db, now=future)
    assert summary == {"skipped": False, "devices_offline": 1, "batches_stale": 1}
    codes = {a["rule_code"] for a in farmer_client.get("/api/v1/alerts").json()["items"]}
    assert codes == {"DEVICE_OFFLINE", "DATA_STALE"}
    # Running again does not duplicate or inflate alerts.
    assert run_checks(db, now=future + timedelta(minutes=5))["devices_offline"] == 0
    alerts = farmer_client.get("/api/v1/alerts").json()["items"]
    assert len(alerts) == 2 and all(a["occurrence_count"] == 1 for a in alerts)
    detail = farmer_client.get(f"/api/v1/batches/{b['id']}").json()
    assert detail["device"]["connection_status"] in ("ONLINE", "OFFLINE")
    # Device reconnects: conditions cleared, still awaiting resolution.
    send(monitored_batch["key"], d["device_code"], temperature_c=25)
    alerts = farmer_client.get("/api/v1/alerts").json()["items"]
    assert all(a["condition_cleared_at"] for a in alerts)


def test_offline_status_in_summaries(monitored_batch, farmer_client, db):
    send(monitored_batch["key"], monitored_batch["device"]["device_code"], grain_moisture_pct=13)
    db.execute(update(Device).values(last_seen_at=datetime.now(UTC) - timedelta(hours=2)))
    db.commit()
    detail = farmer_client.get(f"/api/v1/batches/{monitored_batch['batch']['id']}").json()
    assert detail["monitoring_status"] == "DEVICE_OFFLINE"


# ------------------------------------------------------------------ reports


def test_report_and_csv_export(monitored_batch, farmer_client):
    d, b = monitored_batch["device"], monitored_batch["batch"]
    send(
        monitored_batch["key"],
        d["device_code"],
        grain_moisture_pct=16.0,
        temperature_c=30,
        relative_humidity_pct=70,
        measured_at=now_iso(-90),
    )
    send(
        monitored_batch["key"],
        d["device_code"],
        grain_moisture_pct=14.0,
        temperature_c=28,
        relative_humidity_pct=66,
        measured_at=now_iso(-30),
    )
    farmer_client.post(
        f"/api/v1/batches/{b['id']}/measurements/manual",
        json={"measured_at": now_iso(-10), "grain_moisture_pct": 13.4, "note": "=HYPERLINK(evil)"},
    )
    rep = farmer_client.get(f"/api/v1/reports/batches/{b['id']}").json()
    s = rep["summary"]
    assert s["measurement_count"] == 3 and s["manual_count"] == 1
    assert float(s["grain_moisture"]["min"]) == 13.4
    assert float(s["grain_moisture"]["max"]) == 16.0
    assert float(s["latest_grain_moisture_pct"]) == 13.4
    assert "aflatoxin" in rep["disclaimer"]["en"]
    assert rep["criteria"]["is_validated"] is False

    r = farmer_client.get(f"/api/v1/reports/batches/{b['id']}/export?lang=en")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    text = r.text
    assert "does not measure aflatoxins" in text
    assert "'=HYPERLINK(evil)" in text  # formula injection neutralised
    assert text.count("\n") == 4 + 3

    bad = farmer_client.get(
        f"/api/v1/reports/batches/{b['id']}?from=2026-01-01T00:00:00Z&to=2025-01-01T00:00:00Z"
    )
    assert bad.status_code == 400


# ------------------------------------------------------------------ admin


def test_crop_criteria_admin(admin_client, farmer_client):
    crit = farmer_client.get("/api/v1/crop-criteria").json()[0]
    assert crit["crop_type"] == "MAIZE" and float(crit["max_storage_moisture_pct"]) == 13.5
    assert "EAS 2" in crit["source_reference"]
    url = f"/api/v1/admin/crop-criteria/{crit['id']}"
    assert farmer_client.patch(url, json={"is_validated": True}).status_code == 403
    r = admin_client.patch(url, json={"max_storage_moisture_pct": 13.0})
    assert r.status_code == 422  # source reference required for value changes
    r = admin_client.patch(
        url, json={"max_storage_moisture_pct": 40, "source_reference": "Invalid ordering test"}
    )
    assert r.status_code == 400
    r = admin_client.patch(url, json={"is_validated": True})
    assert r.json()["is_validated"] is True and r.json()["version"] == 1
    r = admin_client.patch(
        url,
        json={
            "max_storage_moisture_pct": 13.0,
            "source_reference": "Local extension guidance 2026",
        },
    )
    body = r.json()
    assert body["version"] == 2 and body["is_validated"] is False
    logs = admin_client.get("/api/v1/admin/audit-logs?action=admin.crop").json()["items"]
    assert logs and logs[0]["details"]["version"] == 2


def test_admin_user_management(admin_client):
    r = admin_client.post(
        "/api/v1/admin/users",
        json={
            "full_name": "Fictional Officer",
            "email": "officer.new@example.com",
            "password": "Officer-pass-1",
            "role": "OFFICER",
        },
    )
    assert r.status_code == 201 and r.json()["role"] == "OFFICER"
    users = admin_client.get("/api/v1/admin/users?role=OFFICER").json()
    assert users["total"] == 1
    me = admin_client.user["id"]
    assert (
        admin_client.patch(f"/api/v1/admin/users/{me}", json={"is_active": False}).status_code
        == 400
    )


def test_health_endpoints():
    c = new_client()
    assert c.get("/health").json()["status"] == "ok"
    ready = c.get("/health/ready").json()
    assert ready["database"] == "ok" and ready["schema_version"] == "0006"
    assert c.get("/api/openapi.json").status_code == 200


def test_ai_disabled_by_default(farmer_client):
    status = farmer_client.get("/api/v1/ai/status").json()
    assert status["enabled"] is False


# ------------------------------------------------------------------ offline edits


def test_offline_edit_conflict_detection(farmer_client):
    b = create_batch(farmer_client, notes="v1")
    url = f"/api/v1/batches/{b['id']}"
    base = b["updated_at"]
    # Edit prepared offline against the current version applies normally.
    r = farmer_client.patch(url, json={"notes": "v2 offline", "expected_updated_at": base})
    assert r.status_code == 200 and r.json()["notes"] == "v2 offline"
    # Replaying the same queued edit (lost response) is accepted, not a conflict.
    r = farmer_client.patch(url, json={"notes": "v2 offline", "expected_updated_at": base})
    assert r.status_code == 200
    # A different edit based on the stale version conflicts instead of overwriting.
    r = farmer_client.patch(
        url, json={"storage_location": "Elsewhere", "expected_updated_at": base}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "edit_conflict"
    assert farmer_client.get(url).json()["storage_location"] != "Elsewhere"
    # Edits without a base version keep working as before.
    assert farmer_client.patch(url, json={"storage_location": "Elsewhere"}).status_code == 200
