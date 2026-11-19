"""Optional AI prediction interface (future Huawei ModelArts / MindSpore integration).

The MVP does NOT depend on this module and ships with AI disabled. No predictions are
generated unless a real, validated model is deployed and configured. There is deliberately
no "demo" provider that returns synthetic predictions.

Intended future task: estimate whether a batch is likely to experience an adverse
moisture-related condition, from validated historical measurements and labelled outcomes
(see docs/ai-roadmap.md for the data requirements and pipeline).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import get_settings


class AIUnavailable(Exception):
    pass


@dataclass(frozen=True)
class PredictionRequest:
    batch_id: str
    crop_type: str
    features: dict  # e.g. aggregated moisture/temperature/humidity history


@dataclass(frozen=True)
class Prediction:
    label: str
    probability: float
    model_version: str


class PredictionProvider(Protocol):
    name: str

    def status(self) -> dict: ...

    def predict(self, request: PredictionRequest) -> Prediction: ...


class DisabledProvider:
    name = "disabled"

    def status(self) -> dict:
        return {
            "enabled": False,
            "provider": self.name,
            "reason": "No validated model is deployed. AI features are disabled in the MVP.",
        }

    def predict(self, request: PredictionRequest) -> Prediction:
        raise AIUnavailable("AI predictions are disabled")


class ModelArtsProvider:
    """Calls a deployed ModelArts real-time inference service.

    Authentication to ModelArts (IAM token or AK/SK signing) must be added when a model is
    deployed; it is intentionally left unimplemented rather than faked.
    """

    name = "huawei_modelarts"

    def __init__(self, endpoint: str, timeout: float) -> None:
        self.endpoint = endpoint
        self.timeout = timeout

    def status(self) -> dict:
        return {"enabled": True, "provider": self.name, "endpoint_configured": bool(self.endpoint)}

    def predict(self, request: PredictionRequest) -> Prediction:  # pragma: no cover - needs cloud
        if not self.endpoint:
            raise AIUnavailable("KS_MODELARTS_ENDPOINT is not configured")
        try:
            resp = httpx.post(
                self.endpoint,
                json={
                    "batch_id": request.batch_id,
                    "crop_type": request.crop_type,
                    "features": request.features,
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            return Prediction(
                label=str(data["label"]),
                probability=float(data["probability"]),
                model_version=str(data.get("model_version", "unknown")),
            )
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise AIUnavailable(f"ModelArts inference failed: {exc}") from exc


def get_provider() -> PredictionProvider:
    s = get_settings()
    if s.ai_enabled:
        return ModelArtsProvider(s.modelarts_endpoint, s.modelarts_timeout_seconds)
    return DisabledProvider()
