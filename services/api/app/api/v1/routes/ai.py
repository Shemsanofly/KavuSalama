from fastapi import APIRouter

from app.api.deps import CurrentUser
from app.core.config import get_settings
from app.integrations.ai import drying_model
from app.integrations.ai.provider import get_provider
from app.services.assistant import assistant_available

router = APIRouter(prefix="/ai", tags=["ai (optional)"])


@router.get("/status")
def ai_status(user: CurrentUser) -> dict:
    """AI components and their status. Spoilage-risk prediction stays disabled until a model is
    validated on real labelled data; insights (physical model) are always available."""
    s = get_settings()
    return {
        **get_provider().status(),
        "insights": {
            "provider": "huawei_modelarts"
            if (s.insights_provider == "modelarts" and s.modelarts_insights_url)
            else "local",
            "model_version": drying_model.MODEL_VERSION,
        },
        "assistant": {
            "available": assistant_available(),
            "provider": "huawei_maas" if assistant_available() else "disabled",
            "model": s.maas_model if assistant_available() else None,
        },
    }
