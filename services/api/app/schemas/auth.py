import re
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.models.enums import Language, Role
from app.schemas.common import ORMModel

PHONE_RE = re.compile(r"^\+?[0-9]{9,15}$")


def normalize_phone(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"[\s\-()]", "", value)
    if not cleaned:
        return None
    # Tanzanian local format 07XXXXXXXX / 06XXXXXXXX -> +255XXXXXXXXX
    if cleaned.startswith("0") and len(cleaned) == 10:
        cleaned = "+255" + cleaned[1:]
    if not PHONE_RE.match(cleaned):
        raise ValueError("Invalid phone number")
    return cleaned


def validate_password_strength(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Password must be at least 8 characters")
    if not (re.search(r"[A-Za-z]", value) and re.search(r"[0-9]", value)):
        raise ValueError("Password must contain letters and numbers")
    return value


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr | None = None
    phone: str | None = None
    password: str = Field(max_length=128)
    preferred_language: Language = Language.SW
    region: str | None = Field(default=None, max_length=80)
    district: str | None = Field(default=None, max_length=80)
    village: str | None = Field(default=None, max_length=80)

    _phone = field_validator("phone")(lambda cls, v: normalize_phone(v))
    _pw = field_validator("password")(lambda cls, v: validate_password_strength(v))

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str | None) -> str | None:
        return v.lower() if v else v

    @model_validator(mode="after")
    def _need_contact(self) -> "RegisterIn":
        if not self.email and not self.phone:
            raise ValueError("Provide an email address or a phone number")
        return self


class LoginIn(BaseModel):
    identifier: str = Field(min_length=3, max_length=254, description="Email or phone number")
    password: str = Field(min_length=1, max_length=128)


class FarmerProfileOut(ORMModel):
    region: str | None
    district: str | None
    village: str | None
    farm_size_acres: Decimal | None


class UserOut(ORMModel):
    id: uuid.UUID
    full_name: str
    email: str | None
    phone: str | None
    role: Role
    preferred_language: Language
    notification_preferences: dict
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None
    farmer_profile: FarmerProfileOut | None = None


class SessionOut(BaseModel):
    user: UserOut
    expires_at: datetime


class ForgotPasswordIn(BaseModel):
    identifier: str = Field(min_length=3, max_length=254)


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(max_length=128)

    _pw = field_validator("new_password")(lambda cls, v: validate_password_strength(v))


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(max_length=128)

    _pw = field_validator("new_password")(lambda cls, v: validate_password_strength(v))


class ProfileUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = None
    preferred_language: Language | None = None
    notification_preferences: dict[str, bool] | None = None
    region: str | None = Field(default=None, max_length=80)
    district: str | None = Field(default=None, max_length=80)
    village: str | None = Field(default=None, max_length=80)
    farm_size_acres: Decimal | None = Field(default=None, ge=0, le=100000)

    _phone = field_validator("phone")(lambda cls, v: normalize_phone(v))

    @field_validator("notification_preferences")
    @classmethod
    def _known_channels(cls, v: dict[str, bool] | None) -> dict[str, bool] | None:
        if v is None:
            return v
        allowed = {"in_app", "sms", "email"}
        unknown = set(v) - allowed
        if unknown:
            raise ValueError(f"Unknown notification channels: {sorted(unknown)}")
        return v


class AdminUserCreateIn(RegisterIn):
    role: Role = Role.FARMER


class AdminUserUpdateIn(BaseModel):
    role: Role | None = None
    is_active: bool | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=120)


class ResetTokenOut(BaseModel):
    reset_token: str
    expires_at: datetime
    note: str
