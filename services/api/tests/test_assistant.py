"""Optional AI assistant on Huawei ModelArts Studio (MaaS): mocked transport, no real calls."""

import json

import httpx
import pytest
from conftest import create_batch, new_client, now_iso, register

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.integrations.huawei_maas.client import MaasClient
from app.models import GrainBatch
from app.services import assistant


def _maas(reply: str, seen: dict | None = None):
    def handler(request: httpx.Request):
        if seen is not None:
            seen["url"] = str(request.url)
            seen["auth"] = request.headers["authorization"]
            seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "deepseek-v4.1-flash-1017",
                "choices": [{"message": {"role": "assistant", "content": reply}}],
                "usage": {"prompt_tokens": 500, "completion_tokens": 60},
            },
        )

    return MaasClient(
        base_url="https://api-ap-southeast-1.modelarts-maas.com/openai/v1/",
        api_key="sk-test",
        model="deepseek-v4.1-flash-1017",
        transport=httpx.MockTransport(handler),
    )


def _wet_batch(farmer_client):
    b = create_batch(farmer_client)
    farmer_client.post(
        f"/api/v1/batches/{b['id']}/measurements/manual",
        json={
            "measured_at": now_iso(-5),
            "grain_moisture_pct": 16.2,
            "temperature_c": 29,
            "relative_humidity_pct": 74,
            "moisture_method": "calibrated_meter",
        },
    )
    return b


def test_grounded_request_to_maas(farmer_client):
    b = _wet_batch(farmer_client)
    seen = {}
    reply = "Unyevu ni 16.2%, juu ya kigezo cha 13.5%. Endelea kukausha kisha pima tena."
    with SessionLocal() as db:
        out = assistant.explain(
            db, db.get(GrainBatch, b["id"]), "sw", None, client=_maas(reply, seen)
        )
    assert out["answer"] == reply and out["guardrail_applied"] is False
    assert seen["url"] == (
        "https://api-ap-southeast-1.modelarts-maas.com/openai/v1/chat/completions"
    )
    assert seen["auth"] == "Bearer sk-test"
    body = seen["body"]
    assert body["model"] == "deepseek-v4.1-flash-1017" and body["stream"] is False
    assert body["messages"][0]["role"] == "system"
    assert "aflatoksini" in body["messages"][0]["content"]
    context = json.loads(
        body["messages"][1]["content"].split("DATA (JSON):\n")[1].split("\n\nQUESTION")[0]
    )
    assert context["latest"]["grain_moisture_pct"] == 16.2
    assert context["rule_evaluation"]["title"].startswith("Unyevu wa nafaka uko juu")
    assert context["open_alerts"][0]["severity"] == "WARNING"
    assert context["insights"]["equilibrium"]["available"] is True


@pytest.mark.parametrize(
    "unsafe",
    [
        "Your maize is safe to store now.",
        "Nafaka yako ni salama kuhifadhi.",
        "The grain is aflatoxin-free.",
    ],
)
def test_guardrail_replaces_safety_claims(farmer_client, unsafe):
    b = _wet_batch(farmer_client)
    with SessionLocal() as db:
        out = assistant.explain(db, db.get(GrainBatch, b["id"]), "en", None, client=_maas(unsafe))
    assert out["guardrail_applied"] is True
    assert "safe" not in out["answer"].lower()
    assert "Continue drying" in out["answer"]  # deterministic rule explanation instead


def test_endpoint_disabled_by_default(farmer_client):
    b = create_batch(farmer_client)
    r = farmer_client.post(f"/api/v1/batches/{b['id']}/assistant", json={})
    assert r.status_code == 404 and r.json()["error"]["code"] == "assistant_disabled"
    assert farmer_client.get("/api/v1/ai/status").json()["assistant"]["available"] is False


def test_endpoint_when_configured(farmer_client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "assistant_provider", "maas")
    monkeypatch.setattr(s, "maas_api_key", "sk-test")
    monkeypatch.setattr(assistant, "_client", lambda: _maas("Endelea kukausha."))
    b = _wet_batch(farmer_client)
    r = farmer_client.post(
        f"/api/v1/batches/{b['id']}/assistant", json={"question": "Nifanye nini?"}
    )
    assert r.status_code == 200 and r.json()["answer"] == "Endelea kukausha."
    assert r.json()["provider"] == "huawei_maas"
    # other farmers cannot ask about this batch
    other = new_client()
    register(other)
    assert other.post(f"/api/v1/batches/{b['id']}/assistant", json={}).status_code == 404
    status = farmer_client.get("/api/v1/ai/status").json()["assistant"]
    assert status == {
        "available": True,
        "provider": "huawei_maas",
        "model": "deepseek-v4.1-flash-1017",
    }
