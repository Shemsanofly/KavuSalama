"""Test fixtures. Tests run against a real PostgreSQL database (KS_TEST_DATABASE_URL) with the
Alembic migrations applied, so constraints, partial indexes and seed data are exercised."""

import os
import uuid
from datetime import UTC, datetime, timedelta

TEST_DB = os.environ.get(
    "KS_TEST_DATABASE_URL",
    "postgresql+psycopg://kavusalama:kavusalama_dev@localhost:5432/kavusalama_test",
)
os.environ.update(
    {
        "KS_APP_ENV": "test",
        "KS_DATABASE_URL": TEST_DB,
        "KS_RATE_LIMIT_AUTH_PER_MINUTE": "1000",
        "KS_RATE_LIMIT_TELEMETRY_PER_MINUTE": "1000",
        "KS_IOTDA_ENABLED": "true",
        "KS_IOTDA_PUSH_TOKEN": "TestIotdaToken1234",
        "KS_MONITOR_ENABLED": "false",
    }
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from app.core.rate_limit import limiter  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.models.enums import Role  # noqa: E402

PASSWORD = "Test-password-123"
SEED_SOURCE: str = ""  # crop_criteria.source_reference as seeded by the migrations
TABLES = [
    "sms_messages",
    "notifications",
    "alert_actions",
    "alerts",
    "measurements",
    "device_assignments",
    "inspections",
    "batch_shares",
    "grain_batches",
    "devices",
    "password_reset_tokens",
    "farmer_profiles",
    "audit_logs",
    "users",
]


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB)
    command.upgrade(cfg, "head")
    global SEED_SOURCE
    with engine.connect() as conn:
        SEED_SOURCE = conn.scalar(text("SELECT source_reference FROM crop_criteria LIMIT 1"))
    yield


@pytest.fixture(autouse=True)
def clean_db():
    yield
    with engine.begin() as conn:
        # users is deleted (not truncated) so TRUNCATE ... CASCADE cannot reach crop_criteria
        # through its updated_by_id foreign key.
        conn.execute(text(f"TRUNCATE {', '.join(t for t in TABLES if t != 'users')} CASCADE"))
        conn.execute(text("DELETE FROM users"))
        conn.execute(
            text(
                "UPDATE crop_criteria SET max_storage_moisture_pct=13.5, moisture_valid_min_pct=6, "
                "moisture_valid_max_pct=35, humidity_warning_pct=70, humidity_exposure_hours=12, "
                "max_storage_temp_c=NULL, stale_after_minutes=180, moisture_sample_spread_pct=2.0, "
                "is_validated=false, version=1, source_reference=:src"
            ),
            {"src": SEED_SOURCE},
        )
    limiter.reset()


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


class ApiClient(TestClient):
    """TestClient that echoes the CSRF cookie like the web app does."""

    def request(self, method, url, **kwargs):
        token = self.cookies.get("ks_csrf")
        if token and method.upper() not in ("GET", "HEAD", "OPTIONS"):
            headers = dict(kwargs.pop("headers", None) or {})
            headers.setdefault("X-CSRF-Token", token)
            kwargs["headers"] = headers
        return super().request(method, url, **kwargs)


def new_client() -> ApiClient:
    return ApiClient(app)


@pytest.fixture
def client() -> ApiClient:
    return new_client()


def register(client: ApiClient, email: str | None = None, **extra) -> dict:
    email = email or f"farmer-{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/api/v1/auth/register",
        json={"full_name": "Fictional Farmer", "email": email, "password": PASSWORD, **extra},
    )
    assert r.status_code == 201, r.text
    return r.json()["user"]


def make_user(role: Role, email: str | None = None) -> User:
    email = email or f"{role.value.lower()}-{uuid.uuid4().hex[:8]}@example.com"
    with SessionLocal() as s:
        u = User(
            email=email,
            full_name=f"Fictional {role.value.title()}",
            role=role,
            password_hash=hash_password(PASSWORD),
        )
        s.add(u)
        s.commit()
        s.refresh(u)
        return u


def login(client: ApiClient, identifier: str) -> dict:
    r = client.post("/api/v1/auth/login", json={"identifier": identifier, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()["user"]


@pytest.fixture
def farmer_client():
    c = new_client()
    user = register(c)
    c.user = user
    return c


@pytest.fixture
def admin_client():
    c = new_client()
    u = make_user(Role.ADMIN)
    c.user = login(c, u.email)
    return c


@pytest.fixture
def officer_client():
    c = new_client()
    u = make_user(Role.OFFICER)
    c.user = login(c, u.email)
    return c


def create_batch(client, **overrides) -> dict:
    body = {
        "crop_type": "MAIZE",
        "harvest_date": (datetime.now(UTC) - timedelta(days=10)).date().isoformat(),
        "quantity_value": 500,
        "quantity_unit": "KG",
        "storage_location": "Fictional store, Iringa",
        **overrides,
    }
    r = client.post("/api/v1/batches", json=body)
    assert r.status_code in (200, 201), r.text
    return r.json()


def provision_device(admin_client, owner_id=None, code=None, simulator=False, **extra):
    code = code or f"KS-{uuid.uuid4().hex[:6].upper()}"
    r = admin_client.post(
        "/api/v1/devices",
        json={
            "device_code": code,
            "name": f"Device {code}",
            "is_simulator": simulator,
            "owner_id": owner_id,
            **extra,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def assign(client, device_id, batch_id):
    r = client.post(f"/api/v1/devices/{device_id}/assign", json={"batch_id": batch_id})
    assert r.status_code == 200, r.text
    return r.json()


def now_iso(delta_minutes: float = 0) -> str:
    return (datetime.now(UTC) + timedelta(minutes=delta_minutes)).isoformat()


def send(device_key: str, device_code: str, client=None, **values):
    c = client or new_client()
    body = {
        "event_id": values.pop("event_id", f"{device_code}-{uuid.uuid4().hex[:10]}"),
        "device_id": device_code,
        "measured_at": values.pop("measured_at", now_iso()),
        **values,
    }
    return c.post("/api/v1/telemetry/measurements", json=body, headers={"X-Device-Key": device_key})


@pytest.fixture
def monitored_batch(farmer_client, admin_client):
    """A farmer batch with an assigned (real, non-simulated) device."""
    batch = create_batch(farmer_client)
    creds = provision_device(admin_client, owner_id=farmer_client.user["id"])
    assign(admin_client, creds["device"]["id"], batch["id"])
    # Pretend the device was paired two days ago so back-dated readings are accepted.
    with SessionLocal() as s:
        s.execute(text("UPDATE device_assignments SET assigned_at = now() - interval '2 days'"))
        s.commit()
    return {"batch": batch, "device": creds["device"], "key": creds["api_key"]}
