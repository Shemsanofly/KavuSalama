"""Moisture assessment with a handheld meter: several samples per entry."""

from conftest import create_batch, now_iso


def _assess(client, batch_id, samples, **extra):
    return client.post(
        f"/api/v1/batches/{batch_id}/measurements/manual",
        json={
            "measured_at": now_iso(-5),
            "samples": samples,
            "moisture_method": "calibrated_meter",
            "meter_model": "Kett PM650",
            **extra,
        },
    )


def test_assessment_stores_average_and_samples(farmer_client):
    b = create_batch(farmer_client)
    r = _assess(farmer_client, b["id"], [13.1, 12.9, 13.0])
    assert r.status_code == 201, r.text
    body = r.json()
    assert float(body["assessment"]["mean"]) == 13.0
    assert body["assessment"]["count"] == 3
    assert [e["rule_code"] for e in body["evaluations"]] == ["MOISTURE_CRITERION_MET"]
    m = farmer_client.get(f"/api/v1/batches/{b['id']}/measurements").json()["items"][0]
    assert m["grain_moisture_pct"] == "13.00" and m["moisture_method"] == "calibrated_meter"


def test_uneven_samples_raise_warning_and_clear_later(farmer_client):
    b = create_batch(farmer_client)
    r = _assess(farmer_client, b["id"], [12.6, 13.0, 15.4])
    codes = {e["rule_code"] for e in r.json()["evaluations"]}
    assert codes == {"MOISTURE_ABOVE_CRITERION", "MOISTURE_UNEVEN"}  # mean 13.67 > 13.5
    alerts = farmer_client.get("/api/v1/alerts").json()["items"]
    assert {a["rule_code"] for a in alerts} == {"MOISTURE_ABOVE_CRITERION", "MOISTURE_UNEVEN"}
    # Later even assessment: conditions cleared (still awaiting the farmer's resolution).
    r = farmer_client.post(
        f"/api/v1/batches/{b['id']}/measurements/manual",
        json={
            "measured_at": now_iso(-1),
            "samples": [13.0, 13.1, 12.9],
            "moisture_method": "calibrated_meter",
        },
    )
    assert [e["rule_code"] for e in r.json()["evaluations"]] == ["MOISTURE_CRITERION_MET"]
    alerts = farmer_client.get("/api/v1/alerts").json()["items"]
    assert all(a["condition_cleared_at"] for a in alerts)


def test_hidden_wet_pocket(farmer_client):
    b = create_batch(farmer_client)
    r = _assess(farmer_client, b["id"], [12.8, 12.8, 14.2])  # mean 13.27, max 14.2
    codes = [e["rule_code"] for e in r.json()["evaluations"]]
    assert codes == ["MOISTURE_CRITERION_MET", "MOISTURE_UNEVEN"]


def test_assessment_validation(farmer_client):
    b = create_batch(farmer_client)
    url = f"/api/v1/batches/{b['id']}/measurements/manual"
    assert _assess(farmer_client, b["id"], [13.0]).status_code == 422  # need >= 2 samples
    assert _assess(farmer_client, b["id"], [13.0, 140]).status_code == 422
    r = farmer_client.post(
        url, json={"measured_at": now_iso(), "samples": [13, 14], "grain_moisture_pct": 13.5}
    )
    assert r.status_code == 422  # either a value or samples


def test_admin_configures_spread(admin_client):
    crit = admin_client.get("/api/v1/crop-criteria").json()[0]
    assert float(crit["moisture_sample_spread_pct"]) == 2.0
    url = f"/api/v1/admin/crop-criteria/{crit['id']}"
    assert admin_client.patch(url, json={"moisture_sample_spread_pct": 1.5}).status_code == 422
    r = admin_client.patch(
        url,
        json={
            "moisture_sample_spread_pct": 1.5,
            "source_reference": "Extension officer guidance, Iringa",
        },
    )
    assert r.status_code == 200 and float(r.json()["moisture_sample_spread_pct"]) == 1.5
