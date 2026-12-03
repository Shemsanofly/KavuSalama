"""Cloud-to-device feedback: LEDs, buzzer and OLED lines (design document §4-§7)."""

from conftest import new_client, now_iso, provision_device


def _status(key):
    return new_client().get("/api/v1/telemetry/device-status", headers={"X-Device-Key": key})


def test_requires_device_key():
    assert new_client().get("/api/v1/telemetry/device-status").status_code == 401
    assert _status("ksd_wrong").status_code == 401


def test_unassigned_device_is_off(admin_client, farmer_client):
    creds = provision_device(admin_client, owner_id=farmer_client.user["id"])
    r = _status(creds["api_key"])
    assert r.status_code == 200
    body = r.json()
    assert body["indicator"] == "off" and body["buzzer"] is False
    assert body["display_lines"][2] == "Hakuna kundi"  # owner's language: Kiswahili


def test_indicator_follows_manual_reading_and_acknowledgement(monitored_batch, farmer_client):
    key, b = monitored_batch["key"], monitored_batch["batch"]
    body = _status(key).json()
    assert body["indicator"] == "yellow"  # no grain moisture measured yet
    assert body["display_lines"][2] == "Pima unyevu"

    # Farmer enters a wet sample from the handheld meter -> red LED + buzzer.
    farmer_client.post(
        f"/api/v1/batches/{b['id']}/measurements/manual",
        json={
            "measured_at": now_iso(-10),
            "grain_moisture_pct": 16.0,
            "moisture_method": "calibrated_meter",
        },
    )
    body = _status(key).json()
    assert body["indicator"] == "red" and body["buzzer"] is True
    assert body["display_lines"][:3] == [b["batch_code"], "Unyevu: 16.0%", "ENDELEA KUKAUSHA"]
    assert all(len(line) <= 21 and line.isascii() for line in body["display_lines"])

    # Acknowledging in the app silences the buzzer; the LED stays red while still too wet.
    alert = farmer_client.get("/api/v1/alerts").json()["items"][0]
    farmer_client.patch(f"/api/v1/alerts/{alert['id']}/acknowledge")
    body = _status(key).json()
    assert body["indicator"] == "red" and body["buzzer"] is False

    # Dried and remeasured: the condition clears, the device turns green.
    farmer_client.post(
        f"/api/v1/batches/{b['id']}/measurements/manual",
        json={
            "measured_at": now_iso(-1),
            "grain_moisture_pct": 13.1,
            "moisture_method": "calibrated_meter",
        },
    )
    body = _status(key).json()
    assert body["indicator"] == "green" and body["monitoring_status"] == "PROCEED_WITH_CHECKS"


def test_english_display_and_heartbeat(monitored_batch, farmer_client):
    farmer_client.patch("/api/v1/auth/me", json={"preferred_language": "en"})
    body = _status(monitored_batch["key"]).json()
    assert body["language"] == "en" and body["display_lines"][2] == "Measure moisture"
    dev = farmer_client.get(f"/api/v1/devices/{monitored_batch['device']['id']}").json()
    assert dev["connection_status"] == "ONLINE"  # polling counts as a heartbeat


def test_user_indicator_endpoint_is_scoped(monitored_batch, farmer_client):
    url = f"/api/v1/devices/{monitored_batch['device']['id']}/indicator"
    assert farmer_client.get(url).json()["indicator"] == "yellow"
    intruder = new_client()
    from conftest import register

    register(intruder)
    assert intruder.get(url).status_code == 404


def test_device_receives_local_rules_for_offline_warnings(monitored_batch, admin_client):
    body = _status(monitored_batch["key"]).json()
    rules = body["local_rules"]
    assert rules["humidity_warning_pct"] == 70.0 and rules["humidity_exposure_hours"] == 12.0
    assert rules["gap_break_minutes"] == 90 and rules["max_storage_temp_c"] is None
    # An administrator changes the criterion: the device picks it up at the next poll.
    crit = admin_client.get("/api/v1/crop-criteria").json()[0]
    admin_client.patch(
        f"/api/v1/admin/crop-criteria/{crit['id']}",
        json={"humidity_warning_pct": 65, "source_reference": "Test: local extension office"},
    )
    rules = _status(monitored_batch["key"]).json()["local_rules"]
    assert rules["humidity_warning_pct"] == 65.0
    assert rules["criteria_version"] == crit["version"] + 1


def test_unassigned_device_has_no_local_rules(admin_client, farmer_client):
    creds = provision_device(admin_client, owner_id=farmer_client.user["id"])
    assert _status(creds["api_key"]).json()["local_rules"] is None
