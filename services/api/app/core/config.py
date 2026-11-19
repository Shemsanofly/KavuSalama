"""Application configuration loaded exclusively from environment variables.

No secrets have defaults that are usable in production: `Settings.validate_production()`
refuses to start the API in production with development placeholder values.
"""

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET_PLACEHOLDER = "dev-insecure-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="KS_", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "KavuSalama API"
    log_level: str = "INFO"
    log_json: bool = False

    database_url: str = "postgresql+psycopg://kavusalama:kavusalama_dev@localhost:5432/kavusalama"

    # --- Authentication -------------------------------------------------------------------
    jwt_secret: str = DEV_SECRET_PLACEHOLDER
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 12
    cookie_secure: bool = False  # MUST be true behind HTTPS in production
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str | None = None
    access_cookie_name: str = "ks_access"
    csrf_cookie_name: str = "ks_csrf"
    csrf_header_name: str = "X-CSRF-Token"
    password_reset_minutes: int = 30

    # Comma separated list of allowed browser origins (only needed when the web app is served
    # from a different origin than the API; the default deployment proxies /api through the
    # same origin).
    cors_origins: str = ""

    # --- Rate limiting (per client IP, in-process) ---------------------------------------
    rate_limit_auth_per_minute: int = 10
    rate_limit_telemetry_per_minute: int = 120

    # --- Telemetry and monitoring ---------------------------------------------------------
    allow_simulated_devices: bool = True
    monitor_interval_seconds: int = 60
    monitor_enabled: bool = True
    device_offline_minutes: int = 30
    clock_skew_tolerance_minutes: int = 10

    # --- Huawei Cloud IoTDA data forwarding (HTTP push) -----------------------------------
    iotda_enabled: bool = False
    # Token configured on the IoTDA forwarding target ("token signature", 3-32 letters/digits).
    # IoTDA sends headers `timestamp`, `nonce`, `signature`, where
    # signature = sha256_hex("".join(sorted([token, timestamp, nonce]))).
    iotda_push_token: str = ""
    iotda_signature_max_age_seconds: int = 300
    iotda_service_id: str = "GrainMonitor"

    # --- Optional AI (Huawei ModelArts) ---------------------------------------------------
    ai_enabled: bool = False
    modelarts_endpoint: str = ""
    modelarts_timeout_seconds: float = 10.0

    # --- Bootstrap ------------------------------------------------------------------------
    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""

    @field_validator("database_url")
    @classmethod
    def _normalize_db_url(cls, value: str) -> str:
        # Huawei RDS / generic URLs often come as postgresql:// - force the psycopg3 driver.
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+psycopg://", 1)
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def validate_production(self) -> None:
        if not self.is_production:
            return
        problems = []
        if self.jwt_secret == DEV_SECRET_PLACEHOLDER or len(self.jwt_secret) < 32:
            problems.append("KS_JWT_SECRET must be set to a random value of 32+ characters")
        if not self.cookie_secure:
            problems.append("KS_COOKIE_SECURE must be true in production (HTTPS only)")
        if self.iotda_enabled and not (16 <= len(self.iotda_push_token) <= 32):
            problems.append("KS_IOTDA_PUSH_TOKEN must be 16-32 letters/digits when IoTDA is on")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
