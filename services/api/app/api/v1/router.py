from fastapi import APIRouter

from app.api.v1.routes import (
    admin,
    ai,
    alerts,
    auth,
    batches,
    dashboard,
    devices,
    health,
    notifications,
    reports,
    rules,
    sms,
    telemetry,
)

api_router = APIRouter(prefix="/api/v1")
for module in (
    health,
    auth,
    dashboard,
    batches,
    alerts,
    devices,
    reports,
    telemetry,
    admin,
    ai,
    notifications,
    rules,
    sms,
):
    api_router.include_router(module.router)
