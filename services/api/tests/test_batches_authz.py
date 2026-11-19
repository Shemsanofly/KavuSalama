"""Batch management and cross-account authorization."""

import uuid

from conftest import create_batch, new_client, provision_device, register, send


def test_create_and_get_batch(farmer_client):
    b = create_batch(farmer_client, notes="First harvest")
    assert b["batch_code"].startswith("MZ-")
    assert b["status"] == "REGISTERED"
    assert b["owner_id"] == farmer_client.user["id"]
    assert b["monitoring_status"] == "MEASUREMENT_UNAVAILABLE"
    assert b["can_edit"] is True
    assert set(b["allowed_transitions"]) == {"DRYING", "CLOSED"}
    got = farmer_client.get(f"/api/v1/batches/{b['id']}").json()
    assert got["notes"] == "First harvest"


def test_future_harvest_date_rejected(farmer_client):
    r = farmer_client.post(
        "/api/v1/batches", json={"harvest_date": "2099-01-01", "storage_location": "Store"}
    )
    assert r.status_code == 422


def test_status_transitions(farmer_client):
    b = create_batch(farmer_client)
    url = f"/api/v1/batches/{b['id']}"
    assert farmer_client.patch(url, json={"status": "STORED"}).status_code == 400
    for s in ("DRYING", "READY_FOR_REVIEW", "STORED"):
        r = farmer_client.patch(url, json={"status": s})
        assert r.status_code == 200 and r.json()["status"] == s
    r = farmer_client.patch(url, json={"status": "CLOSED"})
    assert r.json()["allowed_transitions"] == []
    assert farmer_client.patch(url, json={"storage_location": "Elsewhere"}).status_code == 409


def test_farmer_cannot_access_other_farmers_batch(farmer_client):
    b = create_batch(farmer_client)
    intruder = new_client()
    register(intruder)
    url = f"/api/v1/batches/{b['id']}"
    assert intruder.get(url).status_code == 404
    assert intruder.patch(url, json={"notes": "x"}).status_code == 404
    assert intruder.delete(url).status_code == 404
    assert intruder.get(f"{url}/measurements").status_code == 404
    assert (
        intruder.post(
            f"{url}/measurements/manual",
            json={"measured_at": "2026-11-19T07:00:00Z", "grain_moisture_pct": 14},
        ).status_code
        == 404
    )
    assert intruder.get(f"/api/v1/reports/batches/{b['id']}").status_code == 404
    assert intruder.get(f"/api/v1/reports/batches/{b['id']}/export").status_code == 404
    assert intruder.get("/api/v1/batches").json()["total"] == 0


def test_farmer_cannot_create_batch_for_someone_else(farmer_client):
    r = farmer_client.post(
        "/api/v1/batches",
        json={
            "harvest_date": "2026-10-01",
            "storage_location": "Store",
            "owner_id": str(uuid.uuid4()),
        },
    )
    assert r.status_code == 403


def test_officer_sees_only_shared_batches(farmer_client, officer_client):
    shared = create_batch(farmer_client)
    private = create_batch(farmer_client)
    assert officer_client.get(f"/api/v1/batches/{shared['id']}").status_code == 404
    r = farmer_client.post(
        f"/api/v1/batches/{shared['id']}/shares",
        json={"officer_identifier": officer_client.user["email"]},
    )
    assert r.status_code == 201
    listing = officer_client.get("/api/v1/batches").json()
    assert [b["id"] for b in listing["items"]] == [shared["id"]]
    assert officer_client.get(f"/api/v1/batches/{private['id']}").status_code == 404
    detail = officer_client.get(f"/api/v1/batches/{shared['id']}").json()
    assert detail["can_edit"] is False
    # Officer may not edit, but may add inspections.
    assert (
        officer_client.patch(f"/api/v1/batches/{shared['id']}", json={"notes": "x"}).status_code
        == 403
    )
    r = officer_client.post(
        f"/api/v1/batches/{shared['id']}/inspections",
        json={
            "notes": "Grain visually clean",
            "recommendation": "Dry two more days",
            "observed_moisture_pct": 15.1,
        },
    )
    assert r.status_code == 201
    insp = farmer_client.get(f"/api/v1/batches/{shared['id']}/inspections").json()
    assert insp[0]["recommendation"] == "Dry two more days"
    # Farmers cannot add inspections.
    assert (
        farmer_client.post(
            f"/api/v1/batches/{shared['id']}/inspections", json={"notes": "self inspection"}
        ).status_code
        == 403
    )
    # Unsharing revokes access.
    farmer_client.delete(f"/api/v1/batches/{shared['id']}/shares/{officer_client.user['id']}")
    assert officer_client.get(f"/api/v1/batches/{shared['id']}").status_code == 404


def test_sharing_with_non_officer_fails(farmer_client):
    b = create_batch(farmer_client)
    other = new_client()
    u = register(other)
    r = farmer_client.post(
        f"/api/v1/batches/{b['id']}/shares", json={"officer_identifier": u["email"]}
    )
    assert r.status_code == 404


def test_officer_cannot_create_batches(officer_client):
    r = officer_client.post(
        "/api/v1/batches", json={"harvest_date": "2026-10-01", "storage_location": "Store"}
    )
    assert r.status_code == 403


def test_admin_sees_all_and_non_admin_cannot_admin(farmer_client, admin_client, officer_client):
    create_batch(farmer_client)
    assert admin_client.get("/api/v1/batches").json()["total"] == 1
    for c in (farmer_client, officer_client):
        assert c.get("/api/v1/admin/users").status_code == 403
        assert c.get("/api/v1/admin/audit-logs").status_code == 403
        assert c.post("/api/v1/devices", json={"device_code": "X1", "name": "x"}).status_code == 403


def test_delete_rules(farmer_client, monitored_batch, admin_client):
    empty = create_batch(farmer_client)
    assert farmer_client.delete(f"/api/v1/batches/{empty['id']}").status_code == 200
    b, d = monitored_batch["batch"], monitored_batch["device"]
    send(monitored_batch["key"], d["device_code"], grain_moisture_pct=15)
    r = farmer_client.delete(f"/api/v1/batches/{b['id']}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "batch_has_measurements"


def test_device_visibility(farmer_client, admin_client):
    mine = provision_device(admin_client, owner_id=farmer_client.user["id"])
    other = provision_device(admin_client)
    listing = farmer_client.get("/api/v1/devices").json()
    assert [d["id"] for d in listing["items"]] == [mine["device"]["id"]]
    assert farmer_client.get(f"/api/v1/devices/{other['device']['id']}").status_code == 404
    assert all("api_key" not in d and "api_key_hash" not in d for d in listing["items"])
