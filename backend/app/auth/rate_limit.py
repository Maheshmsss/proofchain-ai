import hashlib

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.auth.proxy import is_trusted_proxy, normalize_ip
from backend.app.auth.redis_store import SharedStoreUnavailableError, get_shared_store
from backend.app.core.config import (
    get_ai_rate_limit_per_minute,
    get_rate_limit_enabled,
    get_rate_limit_login,
    get_rate_limit_password_change,
    get_rate_limit_refresh,
    get_rate_limit_register,
    get_rate_limit_window_seconds,
)
from backend.app.models.audit_log import AuditLog


def client_ip_from_request(request: Request) -> str:
    """Resolve the client IP without trusting attacker-controlled headers.

    Only a configured trusted proxy may supply the client address. The edge
    overwrites X-Forwarded-For with the real peer and also sets X-Real-IP; the
    rightmost valid forwarded hop is used as a fallback for older proxy
    configurations that append rather than replace.
    """
    peer_host = request.client.host if request.client else "unknown"
    if not is_trusted_proxy(peer_host):
        return peer_host

    real_ip = normalize_ip(request.headers.get("x-real-ip"))
    if real_ip:
        return real_ip

    forwarded_for = request.headers.get("x-forwarded-for", "")
    if forwarded_for:
        for hop in reversed(forwarded_for.split(",")):
            resolved = normalize_ip(hop)
            if resolved:
                return resolved
    return peer_host


def _check_bucket(key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
    count, ttl = get_shared_store().incr_with_ttl(key, window_seconds)
    return count <= limit, ttl


def enforce_auth_rate_limit(
    *,
    action: str,
    request: Request,
    db: Session,
    identifier: str | None = None,
) -> None:
    """Enforce rate limiting on public authentication endpoints."""
    if not get_rate_limit_enabled():
        return

    window = get_rate_limit_window_seconds()
    limits = {
        "login": get_rate_limit_login(),
        "register": get_rate_limit_register(),
        "refresh": get_rate_limit_refresh(),
        "password_change": get_rate_limit_password_change(),
        "ai": get_ai_rate_limit_per_minute(),
    }
    limit = limits[action]
    ip = client_ip_from_request(request)

    try:
        allowed_ip, ttl_ip = _check_bucket(f"rl:{action}:ip:{ip}", limit, window)
        allowed_id = True
        ttl_id = 0
        if identifier:
            digest = hashlib.sha256(identifier.strip().casefold().encode("utf-8")).hexdigest()[:24]
            allowed_id, ttl_id = _check_bucket(f"rl:{action}:id:{digest}", limit, window)
    except SharedStoreUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error

    if not allowed_ip or not allowed_id:
        retry_after = max(ttl_ip, ttl_id, 1)
        # A blocked client can send requests much faster than the audit table
        # should grow. Emit at most one row per action/IP/window; the counter
        # above still enforces the limit for every request.
        audit_key = f"rl:audit:{action}:{ip}"
        try:
            should_audit = get_shared_store().set_nx(audit_key, max(1, window), "1")
        except SharedStoreUnavailableError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        if should_audit:
            try:
                db.add(
                    AuditLog(
                        organization_id=None,
                        actor=f"ip:{ip}",
                        action="rate_limit_exceeded",
                        entity_type="Authentication",
                        entity_id=None,
                        details=f"Rate limit exceeded for /auth/{action}",
                    )
                )
                db.commit()
            except Exception:
                db.rollback()
        raise HTTPException(
            status_code=429,
            detail="Too many authentication requests. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )
