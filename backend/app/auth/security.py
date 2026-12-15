from datetime import datetime, timedelta, timezone
from functools import lru_cache
import os
from uuid import uuid4

from backend.app.auth.redis_store import (
    SharedStoreUnavailableError,
    clear_memory_store,
    get_shared_store,
)
from backend.app.core.config import is_production


_DISALLOWED_PLACEHOLDERS = {
    "replace-with-at-least-32-random-characters",
    "changeme",
    "secret",
    "jwt-secret",
    "proofchain-secret",
    "your-secret-key",
}
_PROD_WEAK_FRAGMENTS = (
    "replace-with",
    "test-secret",
    "placeholder",
    "changeme",
    "dev-secret",
    "example",
    "default",
)


class RevokedTokenError(ValueError):
    """Raised when a JWT has been explicitly revoked or invalidated."""


def _validate_jwt_secret(secret: str, *, production: bool) -> str:
    cleaned = secret.strip()
    if len(cleaned) < 32:
        raise RuntimeError(
            "PROOFCHAIN_JWT_SECRET must be configured with at least 32 characters."
        )
    lowered = cleaned.casefold()
    if lowered in _DISALLOWED_PLACEHOLDERS or len(set(cleaned)) < 4:
        raise RuntimeError(
            "PROOFCHAIN_JWT_SECRET uses an insecure placeholder or low-entropy value."
        )
    if production:
        if any(fragment in lowered for fragment in _PROD_WEAK_FRAGMENTS):
            raise RuntimeError(
                "PROOFCHAIN_JWT_SECRET contains a disallowed development/placeholder pattern."
            )
        if len(set(cleaned)) < 12:
            raise RuntimeError(
                "PROOFCHAIN_JWT_SECRET lacks sufficient character diversity for production."
            )
    return cleaned


def revoke_token(jti: str | None, exp: float | int | None = None) -> None:
    """Record a token identifier as revoked until its expiration timestamp."""
    if not jti:
        return
    now_ts = datetime.now(timezone.utc).timestamp()
    exp_ts = float(exp) if exp is not None else now_ts + 60 * 60 * 24 * 30
    ttl = max(1, int(exp_ts - now_ts) + 1)
    get_shared_store().setex(f"rev:jti:{jti}", ttl, "1")


def revoke_user_tokens(user_id: int, *, revoked_before: float | None = None) -> None:
    """Invalidate all previously issued tokens for a user across all workers."""
    ts = revoked_before if revoked_before is not None else datetime.now(timezone.utc).timestamp()
    # Keep past the 30-day maximum refresh token lifetime.
    get_shared_store().setex(f"rev:user:{user_id}", 60 * 60 * 24 * 31, f"{ts:.6f}")


def is_token_revoked(jti: str | None) -> bool:
    """Check whether a token identifier has been revoked."""
    if not jti:
        return False
    return get_shared_store().get(f"rev:jti:{jti}") is not None


def is_user_revoked_before(user_id: int, issued_at: float | int | None) -> bool:
    """Check whether a token was issued at or before a user-wide revocation timestamp."""
    if issued_at is None:
        return False
    raw = get_shared_store().get(f"rev:user:{user_id}")
    if raw is None:
        return False
    try:
        cutoff = float(raw)
    except ValueError as error:
        raise SharedStoreUnavailableError("Invalid user revocation marker in store.") from error
    return float(issued_at) <= cutoff


def clear_revoked_tokens() -> None:
    """Clear the in-memory store (for test isolation)."""
    clear_memory_store()


def _password_hasher():
    try:
        from argon2 import PasswordHasher
    except ImportError as error:
        raise RuntimeError(
            "Authentication requires argon2-cffi. Install the project dependencies."
        ) from error
    return PasswordHasher()


def hash_password(password: str) -> str:
    return _password_hasher().hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if not password or not password_hash:
        return False
    try:
        return bool(_password_hasher().verify(password_hash, password))
    except (RuntimeError, ValueError):
        raise
    except Exception:
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Return True when an existing hash should be upgraded."""
    try:
        return bool(_password_hasher().check_needs_rehash(password_hash))
    except Exception:
        return False


# A fixed, non-credential hash used to equalize login timing when the account
# does not exist (or is inactive). It must use the same Argon2 parameters as
# real hashes so the failed-login cost is indistinguishable.
_DUMMY_PASSWORD = "proofchain-timing-equalizer-not-a-real-credential"


@lru_cache(maxsize=1)
def _dummy_password_hash() -> str:
    return hash_password(_DUMMY_PASSWORD)


def verify_dummy_password(password: str) -> bool:
    try:
        return verify_password(password, _dummy_password_hash())
    except RuntimeError:
        raise
    except Exception:
        return False


def _jwt_module():
    try:
        import jwt
    except ImportError as error:
        raise RuntimeError(
            "Authentication requires PyJWT. Install the project dependencies."
        ) from error
    return jwt


def _jwt_secret() -> str:
    return _validate_jwt_secret(
        os.getenv("PROOFCHAIN_JWT_SECRET", ""),
        production=is_production(),
    )


def _jwt_verification_secrets() -> list[str]:
    secrets = [_jwt_secret()]
    previous_raw = os.getenv("PROOFCHAIN_JWT_PREVIOUS_SECRETS", "").strip()
    if previous_raw:
        prod = is_production()
        for item in previous_raw.split(","):
            if item.strip():
                secrets.append(_validate_jwt_secret(item, production=prod))
    return secrets


def create_token(
    *,
    user_id: int,
    organization_id: int,
    role: str,
    token_type: str,
    minutes: int,
    session_started_at: float | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "org": organization_id,
        "role": role,
        "type": token_type,
        "jti": uuid4().hex,
        "iat": now,
        "iat_ts": now.timestamp(),
        "exp": now + timedelta(minutes=minutes),
    }
    if session_started_at is not None:
        payload["sst"] = float(session_started_at)
    return _jwt_module().encode(payload, _jwt_secret(), algorithm="HS256")


def decode_token(token: str, *, expected_type: str = "access", check_revocation: bool = True) -> dict:
    jwt = _jwt_module()
    secrets = _jwt_verification_secrets()
    last_sig_error = None
    payload = None
    for secret in secrets:
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=["HS256"],
                options={"require": ["exp", "sub", "org", "type"]},
            )
            break
        except jwt.InvalidSignatureError as error:
            last_sig_error = error
            continue
    if payload is None:
        assert last_sig_error is not None
        raise last_sig_error

    if payload.get("type") != expected_type:
        raise ValueError("Invalid token type")
    if check_revocation:
        if is_token_revoked(payload.get("jti")):
            raise RevokedTokenError("Token has been revoked")
        try:
            uid = int(payload["sub"])
        except (TypeError, ValueError) as error:
            raise ValueError("Invalid subject claim") from error
        issued_at = payload.get("iat_ts") if payload.get("iat_ts") is not None else payload.get("iat")
        if is_user_revoked_before(uid, issued_at):
            raise RevokedTokenError("User session has been invalidated")
    return payload
