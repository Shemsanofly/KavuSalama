"""Device assignment, telemetry ingestion, warning generation and alert lifecycle."""

from datetime import UTC, datetime, timedelta

from conftest import assign, create_batch, new_client, now_iso, provision_device, register, send


def test_unauthenticated_telemetry_rejected(monitored_batch):
    c = new_client()
    body = {
        "event_id": "E-1",
        "device_id": monitored_batch["device"]["device_code"],
        "measured_at": now_iso(),
        "temperature_c": 25,
    }
    assert c.post("/api/v1/telemetry/measurements", json=body).status_code == 401
    r = c.post("/api/v1/telemetry/measurements", json=body, headers={"X-Device-Key": "ksd_bad"})
    assert r.status_code == 401


def test_device_id_must_match_credentials(monitored_batch, admin_client):
    other = provision_device(admin_client)
    r = send(other["api_key"], monitored_batch["device"]["device_code"], temperature_c=25)
    assert r.status_code == 403 and r.json()["error"]["code"] == "device_mismatch"


def test_ingest_stores_and_raises_moisture_warning(monitored_batch, farmer_client):
    d, b = monitored_batch["device"], monitored_batch["batch"]
    r = send(
        monitored_batch["key"],
        d["device_code"],
        event_id="KS001-000145",
        temperature_c=30.4,
        relative_humidity_pct=76.0,
        grain_moisture_pct=16.2,
        moisture_source="calibrated_meter",
        battery_pct=82,
    )
    assert r.status_code == 201, r.text
    res = r.json()
    assert res["status"] == "stored" and res["is_simulated"] is False
    assert [e["rule_code"] for e in res["evaluations"]] == ["MOISTURE_ABOVE_CRITERION"]
    assert len(res["alerts_raised"]) == 1

    ms = farmer_client.get(f"/api/v1/batches/{b['id']}/measurements").json()["items"]
    assert ms[0]["grain_moisture_pct"] == "16.20"
    assert ms[0]["moisture_method"] == "calibrated_meter"
    assert ms[0]["source"] == "DEVICE"

    detail = farmer_client.get(f"/api/v1/batches/{b['id']}").json()
    assert detail["monitoring_status"] == "CONTINUE_DRYING"
    assert detail["moisture_evaluation"]["status"] == "CONTINUE_DRYING"
    assert detail["device"]["connection_status"] == "ONLINE"

    dev = farmer_client.get(f"/api/v1/devices/{d['id']}").json()
    assert dev["last_battery_pct"] == 82 and dev["last_seen_at"]

    alerts = farmer_client.get("/api/v1/alerts").json()["items"]
    assert alerts[0]["rule_code"] == "MOISTURE_ABOVE_CRITERION"
    assert alerts[0]["batch_code"] == b["batch_code"]
    assert alerts[0]["triggering_measurement_id"] == res["measurement_id"]
    assert "Endelea kukausha" in alerts[0]["recommended_action"]["sw"]


def test_duplicate_event_is_idempotent(monitored_batch, farmer_client):
    d, b = monitored_batch["device"], monitored_batch["batch"]
    first = send(monitored_batch["key"], d["device_code"], event_id="DUP-1", grain_moisture_pct=16)
    second = send(monitored_batch["key"], d["device_code"], event_id="DUP-1", grain_moisture_pct=16)
    assert first.status_code == 201 and second.status_code == 200
    assert second.json()["status"] == "duplicate"
    assert second.json()["measurement_id"] == first.json()["measurement_id"]
    total = farmer_client.get(f"/api/v1/batches/{b['id']}/measurements").json()["total"]
    assert total == 1
    alert = farmer_client.get("/api/v1/alerts").json()["items"][0]
    assert alert["occurrence_count"] == 1


def test_impossible_values_rejected(monitored_batch):
    d, key = monitored_batch["device"], monitored_batch["key"]
    for values in (
        {"relative_humidity_pct": 120},
        {"grain_moisture_pct": -1},
        {"temperature_c": 300},
        {"battery_pct": 150},
    ):
        r = send(key, d["device_code"], **values)
        assert r.status_code == 422, values
    r = send(key, d["device_code"])  # no values at all
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_values"
    r = send(key, d["device_code"], temperature_c=25, measured_at=now_iso(60 * 24))
    assert r.json()["error"]["code"] == "measured_at_in_future"
    body = {
        "event_id": "naive-time",
        "device_id": d["device_code"],
        "measured_at": "2026-11-19T07:30:00",
        "temperature_c": 20,
    }
    r = new_client().post(
        "/api/v1/telemetry/measurements", json=body, headers={"X-Device-Key": key}
    )
    assert r.status_code == 422  # timezone required


def test_implausible_values_stored_as_suspect(monitored_batch, farmer_client):
    d, b = monitored_batch["device"], monitored_batch["batch"]
    r = send(
        monitored_batch["key"],
        d["device_code"],
        grain_moisture_pct=48,
        temperature_c=71,
        relative_humidity_pct=50,
    )
    assert r.status_code == 201
    res = r.json()
    assert res["quality_status"] == "SUSPECT"
    codes = {e["rule_code"] for e in res["evaluations"]}
    assert codes == {"MOISTURE_INVALID", "SENSOR_READING_INVALID"}
    detail = farmer_client.get(f"/api/v1/batches/{b['id']}").json()
    assert detail["monitoring_status"] == "INSPECTION_REQUIRED"


def test_missing_moisture_is_not_manufactured(monitored_batch, farmer_client):
    d, b = monitored_batch["device"], monitored_batch["batch"]
    r = send(monitored_batch["key"], d["device_code"], temperature_c=27, relative_humidity_pct=60)
    assert r.status_code == 201 and r.json()["evaluations"] == []
    m = farmer_client.get(f"/api/v1/batches/{b['id']}/measurements").json()["items"][0]
    assert m["grain_moisture_pct"] is None and m["moisture_method"] is None
    detail = farmer_client.get(f"/api/v1/batches/{b['id']}").json()
    assert detail["monitoring_status"] == "MEASUREMENT_UNAVAILABLE"
    assert detail["latest"]["temperature_c"] == "27.00"


def test_criterion_met_clears_condition_but_needs_resolution(monitored_batch, farmer_client):
    d, b = monitored_batch["device"], monitored_batch["batch"]
    send(monitored_batch["key"], d["device_code"], grain_moisture_pct=16, measured_at=now_iso(-60))
    r = send(monitored_batch["key"], d["device_code"], grain_moisture_pct=13.1)
    ev = r.json()["evaluations"][0]
    assert ev["rule_code"] == "MOISTURE_CRITERION_MET" and ev["raises_alert"] is False
    assert "other storage requirements" in ev["recommended_action"]["en"]
    alert = farmer_client.get("/api/v1/alerts").json()["items"][0]
    assert alert["status"] == "OPEN" and alert["condition_cleared_at"] is not None
    detail = farmer_client.get(f"/api/v1/batches/{b['id']}").json()
    assert detail["monitoring_status"] == "PROCEED_WITH_CHECKS"
    assert detail["status"] == "REGISTERED"  # never auto-promoted


def test_late_old_reading_does_not_override_newer(monitored_batch, farmer_client):
    d = monitored_batch["device"]
    send(monitored_batch["key"], d["device_code"], grain_moisture_pct=13.0)
    r = send(
        monitored_batch["key"], d["device_code"], grain_moisture_pct=17.0, measured_at=now_iso(-120)
    )
    assert r.status_code == 201 and r.json()["evaluations"] == []
    assert farmer_client.get("/api/v1/alerts").json()["total"] == 0


def test_prolonged_humidity_warning(monitored_batch, farmer_client):
    d, key = monitored_batch["device"], monitored_batch["key"]
    start = datetime.now(UTC) - timedelta(hours=13)
    raised = []
    for i in range(14):
        r = send(
            key,
            d["device_code"],
            relative_humidity_pct=78,
            temperature_c=29,
            measured_at=(start + timedelta(hours=i)).isoformat(),
        )
        assert r.status_code == 201
        raised += [e["rule_code"] for e in r.json()["evaluations"]]
    assert "HUMIDITY_PROLONGED" in raised
    alerts = farmer_client.get("/api/v1/alerts").json()["items"]
    assert [a["rule_code"] for a in alerts] == ["HUMIDITY_PROLONGED"]
    assert alerts[0]["occurrence_count"] >= 1


def test_no_assignment_means_not_stored_but_heartbeat(admin_client, farmer_client):
    creds = provision_device(admin_client, owner_id=farmer_client.user["id"])
    r = send(creds["api_key"], creds["device"]["device_code"], temperature_c=25)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_active_assignment"
    dev = admin_client.get(f"/api/v1/devices/{creds['device']['id']}").json()
    assert dev["last_seen_at"] is not None


def test_closed_batch_rejects_measurements(monitored_batch, farmer_client):
    b, d = monitored_batch["batch"], monitored_batch["device"]
    farmer_client.patch(f"/api/v1/batches/{b['id']}", json={"status": "CLOSED"})
    r = send(monitored_batch["key"], d["device_code"], temperature_c=25)
    assert r.status_code == 409 and r.json()["error"]["code"] == "batch_closed"


def test_simulator_data_is_labelled(admin_client, farmer_client, monkeypatch):
    b = create_batch(farmer_client)
    creds = provision_device(admin_client, owner_id=farmer_client.user["id"], simulator=True)
    assign(admin_client, creds["device"]["id"], b["id"])
    r = send(
        creds["api_key"],
        creds["device"]["device_code"],
        grain_moisture_pct=18,
        moisture_source="calibrated_meter",
    )
    assert r.json()["is_simulated"] is True
    m = farmer_client.get(f"/api/v1/batches/{b['id']}/measurements").json()["items"][0]
    assert m["source"] == "SIMULATOR" and m["is_simulated"] is True
    assert m["moisture_method"] == "simulated"
    assert farmer_client.get("/api/v1/alerts").json()["items"][0]["is_simulated"] is True

    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "allow_simulated_devices", False)
    r = send(creds["api_key"], creds["device"]["device_code"], grain_moisture_pct=18)
    assert r.status_code == 403


def test_assignment_rules(admin_client, farmer_client):
    b1, b2 = create_batch(farmer_client), create_batch(farmer_client)
    creds = provision_device(admin_client, owner_id=farmer_client.user["id"])
    dev_id = creds["device"]["id"]
    # farmer may pair their own device with their own batch
    assert assign(farmer_client, dev_id, b1["id"])["assigned_batch_id"] == b1["id"]
    # reassigning moves the device; only one active assignment
    assert assign(farmer_client, dev_id, b2["id"])["assigned_batch_id"] == b2["id"]
    assert farmer_client.get(f"/api/v1/batches/{b1['id']}").json()["device"] is None
    # other farmer cannot use this device or pair into foreign batch
    other = new_client()
    register(other)
    r = other.post(f"/api/v1/devices/{dev_id}/assign", json={"batch_id": b1["id"]})
    assert r.status_code == 404
    foreign = create_batch(other)
    r = admin_client.post(f"/api/v1/devices/{dev_id}/assign", json={"batch_id": foreign["id"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "owner_mismatch"
    # unassign
    r = farmer_client.post(f"/api/v1/devices/{dev_id}/assign", json={"batch_id": None})
    assert r.json()["assigned_batch_id"] is None


def test_credentials_rotation(admin_client, monitored_batch):
    d = monitored_batch["device"]
    old = monitored_batch["key"]
    new = admin_client.post(f"/api/v1/devices/{d['id']}/credentials").json()["api_key"]
    assert send(old, d["device_code"], temperature_c=20).status_code == 401
    assert send(new, d["device_code"], temperature_c=20).status_code == 201
    logs = admin_client.get("/api/v1/admin/audit-logs?action=device.").json()["items"]
    assert {"device.rotate_credentials", "device.register", "device.assign"} <= {
        entry["action"] for entry in logs
    }


class TestAlertLifecycle:
    def _alert(self, monitored_batch, farmer_client):
        send(
            monitored_batch["key"], monitored_batch["device"]["device_code"], grain_moisture_pct=17
        )
        return farmer_client.get("/api/v1/alerts").json()["items"][0]

    def test_acknowledge_resolve_with_notes(self, monitored_batch, farmer_client):
        alert = self._alert(monitored_batch, farmer_client)
        r = farmer_client.patch(
            f"/api/v1/alerts/{alert['id']}/acknowledge",
            json={"note": "Nimeona, nitaendelea kukausha"},
        )
        assert r.status_code == 200 and r.json()["status"] == "ACKNOWLEDGED"
        r = farmer_client.post(
            f"/api/v1/alerts/{alert['id']}/actions",
            json={"note": "Spread grain on tarpaulin for 2 more days"},
        )
        assert r.json()["actions"][-1]["action_type"] == "CORRECTIVE_ACTION"
        r = farmer_client.patch(
            f"/api/v1/alerts/{alert['id']}/resolve", json={"note": "Remeasured at 13.2%"}
        )
        body = r.json()
        assert body["status"] == "RESOLVED"
        assert [a["action_type"] for a in body["actions"]] == [
            "ACKNOWLEDGED",
            "CORRECTIVE_ACTION",
            "RESOLVED",
        ]
        assert body["triggering_measurement"]["grain_moisture_pct"] == "17.00"
        assert farmer_client.get("/api/v1/alerts").json()["total"] == 0
        assert farmer_client.get("/api/v1/alerts?state=history").json()["total"] == 1
        assert farmer_client.patch(f"/api/v1/alerts/{alert['id']}/resolve").status_code == 400

    def test_new_alert_after_resolution(self, monitored_batch, farmer_client):
        alert = self._alert(monitored_batch, farmer_client)
        farmer_client.patch(f"/api/v1/alerts/{alert['id']}/resolve")
        send(
            monitored_batch["key"],
            monitored_batch["device"]["device_code"],
            grain_moisture_pct=17.5,
        )
        active = farmer_client.get("/api/v1/alerts").json()["items"]
        assert len(active) == 1 and active[0]["id"] != alert["id"]

    def test_other_users_cannot_act(self, monitored_batch, farmer_client, officer_client):
        alert = self._alert(monitored_batch, farmer_client)
        intruder = new_client()
        register(intruder)
        assert intruder.get(f"/api/v1/alerts/{alert['id']}").status_code == 404
        assert intruder.patch(f"/api/v1/alerts/{alert['id']}/acknowledge").status_code == 404
        assert intruder.get("/api/v1/alerts").json()["total"] == 0
        # shared officer can view and comment but not acknowledge
        farmer_client.post(
            f"/api/v1/batches/{monitored_batch['batch']['id']}/shares",
            json={"officer_identifier": officer_client.user["email"]},
        )
        assert officer_client.get(f"/api/v1/alerts/{alert['id']}").status_code == 200
        assert officer_client.patch(f"/api/v1/alerts/{alert['id']}/acknowledge").status_code == 403
        r = officer_client.post(
            f"/api/v1/alerts/{alert['id']}/actions", json={"note": "Please dry for two more days"}
        )
        assert r.json()["actions"][-1]["action_type"] == "NOTE"


def test_dashboard_reflects_stored_data(monitored_batch, farmer_client):
    send(
        monitored_batch["key"],
        monitored_batch["device"]["device_code"],
        grain_moisture_pct=16.2,
        temperature_c=30.4,
        relative_humidity_pct=76,
    )
    dash = farmer_client.get("/api/v1/dashboard").json()
    assert dash["batches"]["total"] == 1
    assert dash["alerts"]["active"] == 1 and dash["alerts"]["warning"] == 1
    assert dash["devices"]["online"] == 1
    assert dash["monitoring_status"] == {"CONTINUE_DRYING": 1}
    assert float(dash["moisture_trend"][0]["grain_moisture_pct"]) == 16.2
    assert dash["active_batches"][0]["latest"]["relative_humidity_pct"] == "76.00"
    types = {a["type"] for a in dash["recent_activity"]}
    assert types == {"measurement", "alert"}


def test_event_id_conflict_across_sources(monitored_batch, admin_client, farmer_client):
    send(
        monitored_batch["key"],
        monitored_batch["device"]["device_code"],
        event_id="SHARED-ID-1",
        temperature_c=25,
    )
    b2 = create_batch(farmer_client)
    creds = provision_device(admin_client, owner_id=farmer_client.user["id"])
    assign(admin_client, creds["device"]["id"], b2["id"])
    r = send(
        creds["api_key"], creds["device"]["device_code"], event_id="SHARED-ID-1", temperature_c=25
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "event_id_conflict"


def test_measurement_before_assignment_rejected(farmer_client, admin_client):
    b = create_batch(farmer_client)
    creds = provision_device(admin_client, owner_id=farmer_client.user["id"])
    assign(admin_client, creds["device"]["id"], b["id"])
    r = send(
        creds["api_key"],
        creds["device"]["device_code"],
        temperature_c=25,
        measured_at=now_iso(-60 * 24),
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "measured_before_assignment"
