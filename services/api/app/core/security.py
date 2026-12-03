"""Password hashing, JWT session tokens, CSRF tokens and device credentials."""

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

_hasher = PasswordHasher()  # Argon2id with library-recommended parameters

# Used to keep login timing similar whether or not the account exists.
_DUMMY_HASH = _hasher.hash("kavusalama-timing-equalizer")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def create_access_token(
    user_id: uuid.UUID, role: str, token_version: int, auth_time: int | None = None
) -> tuple[str, datetime]:
    """`auth_time` is when the password was last entered (Unix seconds); renewed tokens carry
    it forward so the absolute session limit cannot be extended by renewal."""
    settings = get_settings()
    now = datetime.now(UTC)
    auth_time = int(now.timestamp()) if auth_time is None else auth_time
    absolute_end = datetime.fromtimestamp(auth_time, UTC) + timedelta(
        days=settings.session_absolute_days
    )
    expires = min(now + timedelta(minutes=settings.access_token_minutes), absolute_end)
    payload = {
        "auth_time": auth_time,
        "sub": str(user_id),
        "role": role,
        "tv": token_version,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "jti": secrets.token_hex(8),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, expires


def decode_access_token(token: str) -> dict | None:
    settings = get_settings()
    try:
        return jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat"]},
        )
    except jwt.PyJWTError:
        return None


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def generate_device_key() -> tuple[str, str, str]:
    """Return (plaintext_key, sha256_hash, display_prefix).

    The key has 256 bits of entropy, so a fast SHA-256 hash is sufficient for storage.
    The plaintext is shown to the administrator exactly once.
    """
    key = "ksd_" + secrets.token_urlsafe(32)
    return key, sha256_hex(key), key[:10]


def generate_reset_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, sha256_hex(token)


def iotda_signature(token: str, timestamp: str, nonce: str) -> str:
    """Signature documented for IoTDA HTTP(S) forwarding targets with token auth."""
    return sha256_hex("".join(sorted([token, timestamp, nonce])))
