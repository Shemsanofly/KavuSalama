"""Offline rules pack: the phone's provisional advice must match the server exactly."""

import json
from pathlib import Path

from conftest import create_batch, now_iso

from app.rules.offline_pack import build_vectors, static_pack

SHARED = Path(__file__).resolve().parents[3] / "shared" / "rules"
REGENERATE = "run: python -m app.rules.offline_pack --write ../../shared/rules"


def test_shared_pack_matches_server_messages():
    assert json.loads((SHARED / "offline-rules-pack.json").read_text()) == static_pack(), REGENERATE


def test_shared_vectors_match_rules_engine():
    assert json.loads((SHARED / "moisture-vectors.json").read_text()) == build_vectors(), REGENERATE


def test_offline_pack_endpoint_includes_criteria(farmer_client):
    r = farmer_client.get("/api/v1/rules/offline-pack")
    assert r.status_code == 200
    body = r.json()
    assert body["rule_version"] == static_pack()["rule_version"]
    assert set(body["messages"]) == {
        "MOISTURE_INVALID",
        "MOISTURE_ABOVE_CRITERION",
        "MOISTURE_CRITERION_MET",
        "MOISTURE_UNEVEN",
    }
    maize = next(c for c in body["criteria"] if c["crop_type"] == "MAIZE")
    assert maize["max_storage_moisture_pct"] == "13.50"
    assert maize["is_validated"] is False


def test_offline_pack_requires_sign_in(client):
    assert client.get("/api/v1/rules/offline-pack").status_code == 401


def test_server_result_equals_vector_for_synced_reading(farmer_client):
    """A reading queued offline and synced later gets the same texts the phone showed."""
    vector = next(v for v in build_vectors() if v["name"] == "uneven spread and above")
    b = create_batch(farmer_client)
    r = farmer_client.post(
        f"/api/v1/batches/{b['id']}/measurements/manual",
        json={
            "measured_at": now_iso(-1),
            "samples": [float(s) for s in vector["input"]["samples"]],
            "moisture_method": "calibrated_meter",
        },
    )
    assert r.status_code == 201, r.text
    got = [
        {k: e[k] for k in ("rule_code", "title", "explanation", "recommended_action")}
        for e in r.json()["evaluations"]
    ]
    want = [
        {k: e[k] for k in ("rule_code", "title", "explanation", "recommended_action")}
        for e in vector["expected"]
    ]
    assert got == want
