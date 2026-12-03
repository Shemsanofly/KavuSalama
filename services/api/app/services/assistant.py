"""Optional AI assistant: explains a batch's situation in simple language.

Runs on Huawei ModelArts Studio (MaaS) when KS_ASSISTANT_PROVIDER=maas. The model only sees
facts from KavuSalama (batch, latest readings, the rules engine's evaluation, open alerts and
insights). Replies that claim grain safety are replaced by the deterministic explanation. The
rules engine remains the authority; the assistant never changes status or alerts.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.integrations.huawei_maas.client import MaasClient
from app.models import Alert, GrainBatch, Measurement
from app.models.enums import AlertStatus, QualityStatus
from app.rules import engine
from app.services import insights
from app.services.batches import build_summaries
from app.services.criteria import get_engine_criteria

log = get_logger(__name__)

FORBIDDEN = (
    "safe to store",
    "safe for storage",
    "is safe",
    "aflatoxin-free",
    "aflatoxin free",
    "free from aflatoxin",
    "no aflatoxin",
    "guarantee",
    "ni salama",
    "haina sumukuvu",
    "hakuna sumukuvu",
    "hakika",
)

SYSTEM_PROMPT = {
    "sw": (
        "Wewe ni msaidizi wa KavuSalama kwa wakulima wadogo wa mahindi Tanzania. Jibu kwa "
        "Kiswahili rahisi, sentensi fupi, maneno yasiyozidi 120. Tumia TU taarifa zilizotolewa "
        "kwenye JSON. Usiseme kamwe kuwa nafaka ni salama, haina sumukuvu (aflatoksini), au "
        "imehakikishwa; KavuSalama haipimi sumukuvu. Usipingane na tathmini ya kanuni "
        "(rule_evaluation). Taja hatua 1-3 za vitendo. Kama swali haliko kuhusu ukaushaji au "
        "uhifadhi wa nafaka, eleza kwa upole kuwa unaweza kusaidia hayo tu."
    ),
    "en": (
        "You are the KavuSalama assistant for smallholder maize farmers in Tanzania. Answer in "
        "simple English, short sentences, at most 120 words. Use ONLY the facts in the JSON. "
        "Never say the grain is safe, aflatoxin-free or guaranteed; KavuSalama does not measure "
        "aflatoxins. Never contradict the rule evaluation (rule_evaluation). Give 1-3 practical "
        "actions. If the question is not about drying or storing grain, politely say you can only "
        "help with that."
    ),
}


def assistant_available() -> bool:
    s = get_settings()
    return s.assistant_provider == "maas" and bool(s.maas_api_key)


@lru_cache
def _client() -> MaasClient:
    s = get_settings()
    return MaasClient(
        base_url=s.maas_base_url,
        api_key=s.maas_api_key,
        model=s.maas_model,
        timeout=s.maas_timeout_seconds,
    )


def _num(value) -> float | None:
    return float(value) if value is not None else None


def _moisture_evaluation(db: Session, batch: GrainBatch):
    """Same evaluation the batch page shows: rules engine on the latest usable reading."""
    m = db.scalar(
        select(Measurement)
        .where(
            Measurement.batch_id == batch.id,
            Measurement.grain_moisture_pct.is_not(None),
            Measurement.quality_status != QualityStatus.INVALID,
        )
        .order_by(Measurement.measured_at.desc())
        .limit(1)
    )
    if m is None:
        return None
    criteria = get_engine_criteria(db, str(batch.crop_type))
    return engine.evaluate_moisture(
        criteria, m.grain_moisture_pct, m.quality_status == QualityStatus.VALID
    )


def build_context(db: Session, batch: GrainBatch, lang: str) -> dict:
    summary = build_summaries(db, [batch])[0]
    latest = summary.latest
    alerts = db.scalars(
        select(Alert).where(Alert.batch_id == batch.id, Alert.status != AlertStatus.RESOLVED)
    ).all()
    ev = _moisture_evaluation(db, batch)
    ins = insights.batch_insights(db, batch)
    return {
        "batch": {
            "code": batch.batch_code,
            "crop": str(batch.crop_type),
            "status": str(batch.status),
            "harvest_date": batch.harvest_date.isoformat(),
            "storage_location": batch.storage_location,
        },
        "criterion_max_moisture_pct": ins["criterion_pct"],
        "monitoring_status": summary.monitoring_status,
        "latest": {
            "grain_moisture_pct": _num(latest.grain_moisture_pct if latest else None),
            "temperature_c": _num(latest.temperature_c if latest else None),
            "relative_humidity_pct": _num(latest.relative_humidity_pct if latest else None),
            "simulated_data": bool(
                latest and (latest.grain_moisture_is_simulated or latest.environment_is_simulated)
            ),
        },
        "rule_evaluation": {
            "title": ev.title[lang],
            "explanation": ev.explanation[lang],
            "recommended_action": ev.recommended_action[lang],
        }
        if ev
        else None,
        "open_alerts": [
            {
                "title": a.title[lang],
                "recommended_action": a.recommended_action[lang],
                "severity": str(a.severity),
                "acknowledged": a.status == AlertStatus.ACKNOWLEDGED,
            }
            for a in alerts
        ],
        "insights": {"equilibrium": ins["equilibrium"], "drying_forecast": ins["drying_forecast"]},
    }


def _fallback(context: dict, lang: str) -> str:
    ev = context.get("rule_evaluation")
    if ev:
        return f"{ev['explanation']} {ev['recommended_action']}"
    return (
        "Hakuna kipimo cha unyevu wa nafaka bado. Pima sampuli kwa kipimo kilichorekebishwa."
        if lang == "sw"
        else "There is no grain moisture reading yet. Measure samples with a calibrated meter."
    )


def explain(
    db: Session,
    batch: GrainBatch,
    lang: str,
    question: str | None,
    client: MaasClient | None = None,
) -> dict:
    context = build_context(db, batch, lang)
    ask = (
        question.strip()
        if question
        else (
            "Eleza hali ya kundi hili na nifanye nini sasa."
            if lang == "sw"
            else "Explain this batch's situation and what I should do now."
        )
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT[lang]},
        {
            "role": "user",
            "content": f"DATA (JSON):\n{json.dumps(context, ensure_ascii=False)}\n\n"
            f"QUESTION: {ask}",
        },
    ]
    result = (client or _client()).chat(messages)
    answer = result.content
    guardrail = any(term in answer.lower() for term in FORBIDDEN)
    if guardrail or not answer:
        log.warning("assistant_guardrail", batch_id=str(batch.id), empty=not answer)
        answer = _fallback(context, lang)
    log.info(
        "assistant_answer",
        batch_id=str(batch.id),
        model=result.model,
        usage=result.usage,
        guardrail=guardrail,
    )
    return {
        "available": True,
        "provider": "huawei_maas",
        "model": result.model,
        "answer": answer,
        "guardrail_applied": guardrail,
        "question": ask,
        "generated_at": datetime.now(UTC).isoformat(),
    }
