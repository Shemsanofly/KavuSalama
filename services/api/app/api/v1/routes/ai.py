from fastapi import APIRouter

from app.api.deps import CurrentUser
from app.integrations.ai.provider import get_provider

router = APIRouter(prefix="/ai", tags=["ai (optional)"])


@router.get("/status")
def ai_status(user: CurrentUser) -> dict:
    """Reports whether an AI provider is configured. The MVP ships with AI disabled."""
    return get_provider().status()
