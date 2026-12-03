"""Alert actions recorded on a phone while offline and synced later (possibly twice)."""

import uuid
from datetime import UTC, datetime, timedelta

from conftest import create_batch, now_iso


def _alert(client):
    b = create_batch(client)
    client.post(
        f"/api/v1/batches/{b['id']}/measurements/manual",
        json={
            "measured_at": now_iso(-1),
            "grain_moisture_pct": 17,
            "moisture_method": "calibrated_meter",
        },
    )
    return client.get(f"/api/v1/alerts?batch_id={b['id']}").json()["items"][0]


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def test_offline_acknowledge_keeps_phone_time_and_is_idempotent(farmer_client):
    alert = _alert(farmer_client)
    acted = datetime.now(UTC) - timedelta(hours=6)
    body = {
        "note": "Nimeona",
        "client_action_id": str(uuid.uuid4()),
        "client_recorded_at": _iso(acted),
    }
    first = farmer_client.patch(f"/api/v1/alerts/{alert['id']}/acknowledge", json=body)
    assert first.status_code == 200 and first.json()["status"] == "ACKNOWLEDGED"
    assert first.json()["acknowledged_at"].startswith(acted.strftime("%Y-%m-%dT%H:%M"))
    # The phone retries after a lost response: nothing is recorded twice.
    again = farmer_client.patch(f"/api/v1/alerts/{alert['id']}/acknowledge", json=body)
    assert again.status_code == 200
    assert [a["action_type"] for a in again.json()["actions"]] == ["ACKNOWLEDGED"]
    assert again.json()["actions"][0]["client_recorded_at"] is not None


def test_offline_note_is_recorded_once(farmer_client):
    alert = _alert(farmer_client)
    body = {"note": "Nimeanika tena kwenye turubai", "client_action_id": str(uuid.uuid4())}
    for _ in range(2):
        r = farmer_client.post(f"/api/v1/alerts/{alert['id']}/actions", json=body)
        assert r.status_code == 201
    assert len(r.json()["actions"]) == 1


def test_queued_acknowledge_after_resolution_is_a_no_op(farmer_client):
    alert = _alert(farmer_client)
    assert farmer_client.patch(f"/api/v1/alerts/{alert['id']}/resolve").status_code == 200
    r = farmer_client.patch(
        f"/api/v1/alerts/{alert['id']}/acknowledge", json={"client_action_id": str(uuid.uuid4())}
    )
    assert r.status_code == 200 and r.json()["status"] == "RESOLVED"
    # Without an offline id the old behaviour stays: acting on a resolved alert is an error.
    assert farmer_client.patch(f"/api/v1/alerts/{alert['id']}/acknowledge").status_code == 400


def test_implausible_phone_time_falls_back_to_server_time(farmer_client):
    alert = _alert(farmer_client)
    future = datetime.now(UTC) + timedelta(days=2)
    r = farmer_client.patch(
        f"/api/v1/alerts/{alert['id']}/resolve",
        json={"client_action_id": str(uuid.uuid4()), "client_recorded_at": _iso(future)},
    )
    resolved = datetime.fromisoformat(r.json()["resolved_at"].replace("Z", "+00:00"))
    assert abs((resolved - datetime.now(UTC)).total_seconds()) < 60
    assert r.json()["actions"][-1]["client_recorded_at"] is None


def test_offline_id_cannot_replay_on_another_users_alert(farmer_client):
    from conftest import new_client, register

    alert = _alert(farmer_client)
    other = new_client()
    register(other)
    r = other.post(
        f"/api/v1/alerts/{alert['id']}/actions",
        json={"note": "jaribio", "client_action_id": str(uuid.uuid4())},
    )
    assert r.status_code == 404
