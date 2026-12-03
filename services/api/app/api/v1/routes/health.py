from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.deps import DbSession
from app.core.config import get_settings
from app.services.assistant import assistant_available

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness probe")
def health() -> dict:
    s = get_settings()
    return {"status": "ok", "service": "kavusalama-api", "environment": s.app_env}


@router.get("/health/ready", summary="Readiness probe (checks the database)")
def ready(db: DbSession):
    try:
        db.execute(text("SELECT 1"))
        version = db.scalar(text("SELECT version_num FROM alembic_version"))
    except Exception:  # noqa: BLE001
        return JSONResponse(
            status_code=503, content={"status": "unavailable", "database": "unreachable"}
        )
    s = get_settings()
    return {
        "status": "ok",
        "database": "ok",
        "schema_version": version,
        "integrations": {
            "huawei_iotda": "enabled" if s.iotda_enabled else "disabled",
            "ai_modelarts": "enabled" if s.ai_enabled else "disabled",
            "insights": "huawei_modelarts"
            if (s.insights_provider == "modelarts" and s.modelarts_insights_url)
            else "local",
            "sms": s.sms_provider,
            "assistant_maas": "enabled" if assistant_available() else "disabled",
            "simulated_devices": "allowed" if s.allow_simulated_devices else "blocked",
        },
    }
