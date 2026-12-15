"""Per-account login protection with progressive backoff and short lockout.

State lives in the existing shared Redis store, so counters are shared across
workers and fail closed when the store is unavailable. Keys are derived from a
SHA-256 digest of the normalized email, never the raw address.
"""

import hashlib
import os
import time

from backend.app.auth.redis_store import get_shared_store


def _enabled() -> bool:
    return os.getenv("PROOFCHAIN_AUTH_LOCKOUT_ENABLED", "yes").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


def failure_threshold() -> int:
    return _int_env("PROOFCHAIN_AUTH_LOCKOUT_FAILURES", 5)


def hourly_threshold() -> int:
    return _int_env("PROOFCHAIN_AUTH_LOCKOUT_HOURLY_FAILURES", 20)


def lockout_seconds() -> int:
    return _int_env("PROOFCHAIN_AUTH_LOCKOUT_SECONDS", 900)


def _digest(identifier: str) -> str:
    return hashlib.sha256(identifier.strip().casefold().encode("utf-8")).hexdigest()


def _failure_key(identifier: str) -> str:
    return f"auth:fail:{_digest(identifier)}"


def _hourly_key(identifier: str) -> str:
    return f"auth:failhour:{_digest(identifier)}"


def _lock_key(identifier: str) -> str:
    return f"auth:lock:{_digest(identifier)}"


def check_login_allowed(identifier: str) -> tuple[bool, int]:
    """Return ``(allowed, retry_after_seconds)`` before password verification.

    Locked accounts and accounts above the failure threshold receive the same
    generic response as a rate-limited request. The check is identical for
    existing and non-existent email addresses.
    """
    if not _enabled():
        return True, 0

    store = get_shared_store()
    now = time.time()

    raw_lock = store.get(_lock_key(identifier))
    if raw_lock:
        try:
            remaining = int(float(raw_lock) - now)
        except (TypeError, ValueError):
            remaining = lockout_seconds()
        if remaining > 0:
            return False, remaining
        # Expired marker left behind by the store's lazy pruning.
        store.setex(_lock_key(identifier), 1, "0")

    raw_failures = store.get(_failure_key(identifier))
    try:
        failures = int(raw_failures) if raw_failures else 0
    except ValueError:
        failures = 0
    threshold = failure_threshold()
    if failures >= threshold:
        backoff = min(60, 2 ** min(6, max(0, failures - threshold)))
        return False, max(2, backoff)
    return True, 0


def record_login_failure(identifier: str) -> None:
    """Increment failure counters and lock the account at the hourly limit."""
    if not _enabled():
        return
    store = get_shared_store()
    store.incr_with_ttl(_failure_key(identifier), 15 * 60)
    hourly_count, _ = store.incr_with_ttl(_hourly_key(identifier), 60 * 60)
    if hourly_count >= hourly_threshold():
        ttl = lockout_seconds()
        store.setex(_lock_key(identifier), ttl, str(time.time() + ttl))


def clear_login_failures(identifier: str) -> None:
    """Reset the counters after a successful login."""
    if not _enabled():
        return
    store = get_shared_store()
    store.setex(_failure_key(identifier), 1, "0")
    store.setex(_hourly_key(identifier), 1, "0")


def should_audit_throttle(identifier: str, window_seconds: int = 300) -> bool:
    """At most one ``login_throttled`` audit row per identifier per window."""
    if not _enabled():
        return False
    return get_shared_store().set_nx(
        f"auth:audit:{_digest(identifier)}", max(1, window_seconds), "1"
    )
