import asyncio
import time
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.api.v1.routes import health
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging, get_logger
from app.jobs.monitor import monitor_loop

settings = get_settings()
configure_logging(settings.log_level, settings.log_json)
log = get_logger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_production()
    stop = asyncio.Event()
    task = None
    if settings.monitor_enabled and settings.app_env != "test":
        task = asyncio.create_task(monitor_loop(stop))
    log.info("startup", env=settings.app_env, iotda=settings.iotda_enabled, ai=settings.ai_enabled)
    yield
    stop.set()
    if task:
        await task


app = FastAPI(
    title="KavuSalama API",
    version="0.1.0",
    description=(
        "Grain drying and storage monitoring for smallholder maize farmers. "
        "KavuSalama reports measurements against configured criteria; it does not measure "
        "aflatoxins or certify grain safety."
    ),
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)
install_error_handlers(app)

if settings.cors_origin_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", settings.csrf_header_name],
    )


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    structlog.contextvars.bind_contextvars(request_id=request_id[:64])
    start = time.perf_counter()
    try:
        response = await call_next(request)
    finally:
        structlog.contextvars.clear_contextvars()
    duration_ms = round((time.perf_counter() - start) * 1000, 1)
    response.headers["X-Request-ID"] = request_id[:64]
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.url.path.startswith("/api/v1"):
        response.headers["Cache-Control"] = "no-store"
    if not request.url.path.endswith("/health"):
        log.info(
            "request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=duration_ms,
            request_id=request_id,
        )
    return response


app.include_router(health.router)  # /health and /health/ready for load balancers
app.include_router(api_router)
