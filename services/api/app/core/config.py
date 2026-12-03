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
    # Sliding session: a sign-in stays valid while the user keeps coming back at least once
    # every `access_token_minutes` (farmers on intermittent networks may be offline for days),
    # and the cookie is renewed at most every `session_renew_after_minutes`. After
    # `session_absolute_days` the user must enter the password again. Logout-everywhere and
    # password changes still revoke every session immediately (token_version).
    access_token_minutes: int = 60 * 24 * 7
    session_renew_after_minutes: int = 60
    session_absolute_days: int = 30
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
    device_status_poll_seconds: int = 60  # how often devices fetch their LED/OLED state

    # --- Huawei Cloud IoTDA data forwarding (HTTP push) -----------------------------------
    iotda_enabled: bool = False
    # Token configured on the IoTDA forwarding target ("token signature", 3-32 letters/digits).
    # IoTDA sends headers `timestamp`, `nonce`, `signature`, where
    # signature = sha256_hex("".join(sorted([token, timestamp, nonce]))).
    iotda_push_token: str = ""
    iotda_signature_max_age_seconds: int = 300
    iotda_service_id: str = "GrainMonitor"

    # --- Alert notifications: SMS via Huawei Cloud Message & SMS (MSGSMS) ---------------
    sms_provider: Literal["disabled", "console", "huawei", "africastalking"] = "disabled"
    sms_min_severity: Literal["WARNING", "CRITICAL"] = "CRITICAL"
    sms_include_simulated: bool = False  # never spend SMS credit on simulator data by default
    sms_param_max_len: int = 60  # per template variable; must fit your approved template
    huawei_sms_url: str = ""  # application access address, e.g. https://smsapi.<region>...:443
    huawei_sms_app_key: str = ""
    huawei_sms_app_secret: str = ""
    huawei_sms_sender: str = ""  # channel number ("from") of the SMS application
    huawei_sms_template_id: str = ""
    huawei_sms_status_callback: str = ""
    # Template for replies to SMS commands: three text variables, e.g.
    # "KavuSalama: ${TXT_1}${TXT_2}${TXT_3}" (each up to sms_param_max_len characters).
    huawei_sms_reply_template_id: str = ""

    # Africa's Talking (Tanzanian shortcodes; replies come from the number farmers text)
    africastalking_username: str = ""  # "sandbox" for the sandbox
    africastalking_api_key: str = ""
    africastalking_sender: str = ""  # shortcode or registered sender ID
    africastalking_sandbox: bool = False

    # --- Two-way SMS (basic phones, no internet) -------------------------------------------
    # Farmers text commands such as "KAVU MZ-123 13.2 13.5" to a number. Inbound SMS arrives
    # through a webhook: a generic signed webhook (for a local SMS aggregator) or the Huawei
    # Cloud uplink-SMS callback (only where Huawei offers inbound SMS). Off by default.
    sms_inbound_enabled: bool = False
    sms_inbound_secret: str = ""  # HMAC key (generic webhook) / callback token (Huawei)
    sms_inbound_number: str = ""  # the number farmers text, shown in the app
    sms_inbound_max_per_hour: int = 20  # per phone number; protects SMS credit
    # Keyword of a shared shortcode (e.g. "KAVUSALAMA"); stripped before the command.
    sms_inbound_keyword: str = ""

    # --- Optional AI (Huawei ModelArts) ---------------------------------------------------
    ai_enabled: bool = False  # spoilage-risk prediction: disabled until a validated model exists
    modelarts_endpoint: str = ""
    modelarts_timeout_seconds: float = 10.0
    # Insights (equilibrium moisture + drying estimate): "local" or a ModelArts real-time service
    insights_provider: Literal["local", "modelarts"] = "local"
    modelarts_insights_url: str = ""  # service "API URL" from the ModelArts console
    modelarts_app_code: str = ""  # APP authentication (X-Apig-AppCode), preferred
    modelarts_auth_token: str = ""  # or a project-scoped IAM token (X-Auth-Token, 24 h)
    # Optional assistant on Huawei ModelArts Studio (MaaS), OpenAI-compatible API
    assistant_provider: Literal["disabled", "maas"] = "disabled"
    maas_base_url: str = "https://api-ap-southeast-1.modelarts-maas.com/openai/v1"
    maas_api_key: str = ""
    maas_model: str = "deepseek-v4.1-flash-1017"
    maas_timeout_seconds: float = 20.0
    rate_limit_assistant_per_minute: int = 6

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
        if self.sms_provider == "huawei" and not all(
            [
                self.huawei_sms_url,
                self.huawei_sms_app_key,
                self.huawei_sms_app_secret,
                self.huawei_sms_sender,
                self.huawei_sms_template_id,
            ]
        ):
            problems.append("KS_HUAWEI_SMS_* settings are required when KS_SMS_PROVIDER=huawei")
        if self.sms_provider == "africastalking" and not (
            self.africastalking_username and self.africastalking_api_key
        ):
            problems.append("KS_AFRICASTALKING_USERNAME and _API_KEY are required for SMS")
        if self.sms_inbound_enabled and len(self.sms_inbound_secret) < 24:
            problems.append("KS_SMS_INBOUND_SECRET must be 24+ characters when inbound SMS is on")
        if (
            self.sms_inbound_enabled
            and self.sms_provider == "huawei"
            and not self.huawei_sms_reply_template_id
        ):
            problems.append("KS_HUAWEI_SMS_REPLY_TEMPLATE_ID is required for SMS command replies")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
