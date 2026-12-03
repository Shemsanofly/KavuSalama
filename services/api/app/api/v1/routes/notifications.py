from fastapi import APIRouter

from app.api.deps import CurrentUser
from app.core.config import get_settings
from app.services.notifications import sms_available

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("/channels")
def channels(user: CurrentUser) -> dict:
    """Which notification channels are connected in this deployment."""
    s = get_settings()
    return {
        "in_app": {"available": True},
        "sms": {
            "available": sms_available(),
            "provider": s.sms_provider,
            "min_severity": s.sms_min_severity,
        },
        "sms_commands": {
            "available": s.sms_inbound_enabled and bool(s.sms_inbound_secret),
            "number": s.sms_inbound_number or None,
        },
        "email": {"available": False},
    }
