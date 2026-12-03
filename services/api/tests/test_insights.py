"""Insights: equilibrium moisture (ASABE D245 modified Henderson) and drying estimate."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import create_batch, now_iso

from app.core.config import get_settings
from app.integrations.ai import drying_model as dm

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "temp,rh,expected",
    [(25, 70, 14.2), (25, 60, 12.5), (25, 80, 16.2), (30, 65, 12.9), (20, 75, 15.6)],
)
def test_emc_matches_maize_isotherm(temp, rh, expected):
    assert dm.emc_wet_basis(temp, rh) == pytest.approx(expected, abs=0.05)


def test_emc_rejects_out_of_range():
    assert dm.emc_wet_basis(25, 100) is None and dm.emc_wet_basis(80, 60) is None


def _curve(me=12.0, m0=20.0, k=0.08, hours=(0, 4, 8, 12, 16)):
    import math

    return [(NOW - timedelta(hours=16 - h), me + (m0 - me) * math.exp(-k * h)) for h in hours]


def test_forecast_recovers_known_drying_curve():
    pts = _curve()
    fc = dm.forecast(pts, 13.5, 12.0, NOW)
    assert fc.status == "forecast" and fc.confidence == "high" and fc.r2 > 0.99
    assert fc.rate_per_hour == pytest.approx(0.08, abs=0.002)
    # true remaining time: ln((M_now - Me)/(13.5 - Me))/k
    import math

    m_now = pts[-1][1]
    expected = math.log((m_now - 12) / 1.5) / 0.08
    assert fc.hours_to_criterion == pytest.approx(expected, abs=0.5)


def test_forecast_edge_cases():
    assert dm.forecast([], 13.5, 12, NOW).status == "insufficient_data"
    assert dm.forecast(_curve(hours=(0, 2)), 13.5, 12, NOW).reason == "need_more_readings"
    assert dm.forecast([(NOW, 13.0)], 13.5, 12, NOW).status == "already_met"
    humid = dm.forecast(_curve(), 13.5, 14.2, NOW)  # air would re-wet above the criterion
    assert humid.status == "not_reachable" and humid.reason == "air_too_humid"
    rising = [(NOW - timedelta(hours=h), 15 + (8 - h) * 0.1) for h in (8, 6, 4, 2, 0)]
    assert dm.forecast(rising, 13.5, 12, NOW).status in ("not_reachable", "insufficient_data")


def test_run_contract():
    out = dm.run(
        {
            "now": NOW.isoformat(),
            "criterion_pct": 13.5,
            "moisture": [[t.isoformat(), m] for t, m in _curve()],
            "environment": [[(NOW - timedelta(hours=h)).isoformat(), 28.0, 55.0] for h in range(6)],
        }
    )
    assert out["model_version"] == dm.MODEL_VERSION
    assert out["equilibrium"]["relation"] == "drying" and out["equilibrium"]["emc_pct"] < 13.5
    assert out["drying_forecast"]["status"] == "forecast"


def _seed_drying(farmer_client, batch_id):
    for hours_ago, m in [(20, 19.5), (15, 17.2), (10, 15.6), (5, 14.6)]:
        farmer_client.post(
            f"/api/v1/batches/{batch_id}/measurements/manual",
            json={
                "measured_at": now_iso(-60 * hours_ago),
                "grain_moisture_pct": m,
                "temperature_c": 30,
                "relative_humidity_pct": 55,
                "moisture_method": "calibrated_meter",
            },
        )


def test_insights_endpoint_local(farmer_client):
    b = create_batch(farmer_client)
    _seed_drying(farmer_client, b["id"])
    body = farmer_client.get(f"/api/v1/batches/{b['id']}/insights").json()
    assert body["provider"] == "local"
    assert body["equilibrium"]["available"] and body["equilibrium"]["relation"] == "drying"
    fc = body["drying_forecast"]
    assert fc["status"] == "forecast" and fc["hours_to_criterion"] > 0 and fc["points"] == 4
    assert "certify" in body["disclaimer"]["en"]


def test_insights_modelarts_and_fallback(farmer_client, monkeypatch):
    from app.services import insights

    s = get_settings()
    monkeypatch.setattr(s, "insights_provider", "modelarts")
    monkeypatch.setattr(s, "modelarts_insights_url", "https://example.invalid/v1/infers/x")
    b = create_batch(farmer_client)
    _seed_drying(farmer_client, b["id"])
    from app.db.session import SessionLocal
    from app.models import GrainBatch

    with SessionLocal() as db:
        batch = db.get(GrainBatch, b["id"])
        remote_calls = []

        def fake_remote(payload):
            remote_calls.append(payload)
            return dm.run(payload)  # the deployed service runs the same model

        ok = insights.batch_insights(db, batch, remote=fake_remote)
        assert ok["provider"] == "huawei_modelarts" and remote_calls
        assert remote_calls[0]["criterion_pct"] == 13.5 and len(remote_calls[0]["moisture"]) == 4

        def broken(payload):
            raise RuntimeError("service unavailable")

        fb = insights.batch_insights(db, batch, remote=broken)
        assert fb["provider"] == "local_fallback"
        assert fb["drying_forecast"] == ok["drying_forecast"]


def test_ai_status(farmer_client):
    body = farmer_client.get("/api/v1/ai/status").json()
    assert body["enabled"] is False and body["insights"]["provider"] == "local"
