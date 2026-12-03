"""Batch insights: equilibrium moisture of the store air and drying-time estimate.

Providers (KS_INSIGHTS_PROVIDER):
  local      run the model in the API process (default)
  modelarts  call the same model deployed as a Huawei ModelArts real-time service
             (POST <service API URL>, JSON; auth: X-Apig-AppCode or X-Auth-Token). If the
             service fails, the local model answers and the response says so.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.integrations.ai import drying_model
from app.models import GrainBatch, Measurement
from app.models.enums import QualityStatus
from app.services.criteria import get_engine_criteria

log = get_logger(__name__)

DISCLAIMER = {
    "sw": "Haya ni makadirio ya kusaidia uamuzi. Thibitisha kwa kipimo cha unyevu "
    "kilichorekebishwa; makadirio hayabadilishi tahadhari wala hayathibitishi usalama wa nafaka.",
    "en": "These are estimates to support decisions. Confirm with a calibrated moisture meter; "
    "estimates do not change alerts or certify grain safety.",
}


def build_payload(db: Session, batch: GrainBatch, now: datetime) -> dict:
    criteria = get_engine_criteria(db, str(batch.crop_type))
    since = now - timedelta(days=drying_model.LOOKBACK_DAYS)
    rows = db.scalars(
        select(Measurement)
        .where(
            Measurement.batch_id == batch.id,
            Measurement.measured_at >= since,
            Measurement.quality_status == QualityStatus.VALID,
        )
        .order_by(Measurement.measured_at)
    ).all()
    return {
        "now": now.isoformat(),
        "criterion_pct": float(criteria.max_storage_moisture_pct),
        "moisture": [
            [m.measured_at.isoformat(), float(m.grain_moisture_pct)]
            for m in rows
            if m.grain_moisture_pct is not None
        ],
        "environment": [
            [m.measured_at.isoformat(), float(m.temperature_c), float(m.relative_humidity_pct)]
            for m in rows
            if m.temperature_c is not None and m.relative_humidity_pct is not None
        ],
    }


def _call_modelarts(payload: dict) -> dict:
    s = get_settings()
    headers = {"Content-Type": "application/json"}
    if s.modelarts_app_code:
        headers["X-Apig-AppCode"] = s.modelarts_app_code
    elif s.modelarts_auth_token:
        headers["X-Auth-Token"] = s.modelarts_auth_token
    resp = httpx.post(
        s.modelarts_insights_url,
        json={"data": payload},
        headers=headers,
        timeout=s.modelarts_timeout_seconds,
    )
    resp.raise_for_status()
    body = resp.json()
    if "equilibrium" not in body or "drying_forecast" not in body:
        raise ValueError("Unexpected ModelArts response")
    return body


def batch_insights(
    db: Session, batch: GrainBatch, now: datetime | None = None, remote=_call_modelarts
) -> dict:
    now = now or datetime.now(UTC)
    payload = build_payload(db, batch, now)
    s = get_settings()
    provider = "local"
    result = None
    if s.insights_provider == "modelarts" and s.modelarts_insights_url:
        try:
            result = remote(payload)
            provider = "huawei_modelarts"
        except Exception as exc:  # noqa: BLE001 - fall back to the identical local model
            log.warning("modelarts_insights_failed", error=str(exc)[:200])
            provider = "local_fallback"
    if result is None:
        result = drying_model.run(payload)
    return {
        "provider": provider,
        "model_version": result.get("model_version", drying_model.MODEL_VERSION),
        "criterion_pct": payload["criterion_pct"],
        "equilibrium": result["equilibrium"],
        "drying_forecast": result["drying_forecast"],
        "generated_at": now.isoformat(),
        "disclaimer": DISCLAIMER,
    }
