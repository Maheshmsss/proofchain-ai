"""Phase 4 Wave 0 regression tests.

Covers trusted-proxy client identity, trusted-host validation, login timing
equalization, organization-switch refresh revocation, authorization-denial
auditing and rate-limit audit de-duplication.
"""

import json
from uuid import uuid4

from sqlalchemy.orm import Session
from starlette.requests import Request

from backend.app.api.dependencies import get_db
from backend.app.auth.proxy import clear_proxy_cache, is_trusted_proxy, normalize_ip
from backend.app.auth.rate_limit import client_ip_from_request
from backend.app.auth.redis_store import clear_memory_store, get_shared_store
from backend.app.models.audit_log import AuditLog
from backend.app.models.organization import Organization, OrganizationMembership, User
from backend.main import app


def _request(
    *,
    peer: str | None = "10.1.2.3",
    headers: dict[str, str] | None = None,
    path: str = "/auth/login",
    method: str = "GET",
) -> Request:
    raw_headers = [
        (name.lower().encode("latin-1"), value.encode("latin-1"))
        for name, value in (headers or {}).items()
    ]
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": raw_headers,
        "server": ("testserver", 80),
        "client": (peer, 54321) if peer else None,
    }
    return Request(scope)


def _db() -> Session:
    return next(app.dependency_overrides[get_db]())


def _unique_email(prefix: str = "wave0") -> str:
    return f"{prefix}-{uuid4().hex[:12]}@example.invalid"


def test_normalize_ip_accepts_ports_and_ipv6():
    assert normalize_ip("127.0.0.1") == "127.0.0.1"
    assert normalize_ip("127.0.0.1:8000") == "127.0.0.1"
    assert normalize_ip("[2001:db8::1]:443") == "2001:db8::1"
    assert normalize_ip("not-an-ip") is None
    assert normalize_ip("") is None


def test_trusted_proxy_cidr_and_service_names(monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_TRUSTED_PROXY_HOSTS", "10.0.0.0/8,edge")
    clear_proxy_cache()
    assert is_trusted_proxy("10.20.30.40") is True
    assert is_trusted_proxy("192.168.1.5") is False
    # An unresolvable Docker service name never matches an IP peer, but the
    # literal peer name does.
    assert is_trusted_proxy("edge") is True
    assert is_trusted_proxy(None) is False


def test_client_ip_ignores_spoofed_headers_from_untrusted_peer(monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_TRUSTED_PROXY_HOSTS", "10.0.0.0/8")
    clear_proxy_cache()
    request = _request(
        peer="192.168.1.9",
        headers={
            "x-real-ip": "203.0.113.7",
            "x-forwarded-for": "203.0.113.8, 203.0.113.9",
        },
    )
    assert client_ip_from_request(request) == "192.168.1.9"


def test_client_ip_uses_real_ip_from_trusted_peer(monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_TRUSTED_PROXY_HOSTS", "10.0.0.0/8")
    clear_proxy_cache()
    request = _request(
        peer="10.1.2.3",
        headers={
            "x-real-ip": "198.51.100.10",
            "x-forwarded-for": "1.2.3.4, 5.6.7.8",
        },
    )
    assert client_ip_from_request(request) == "198.51.100.10"


def test_client_ip_uses_rightmost_valid_hop_when_real_ip_missing(monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_TRUSTED_PROXY_HOSTS", "10.0.0.0/8")
    clear_proxy_cache()
    request = _request(
        peer="10.1.2.3",
        headers={"x-forwarded-for": "1.2.3.4, 198.51.100.22"},
    )
    assert client_ip_from_request(request) == "198.51.100.22"


def test_trusted_host_validation(client):
    allowed = client.get("/health")
    assert allowed.status_code == 200
    rejected = client.get("/health", headers={"host": "evil.example"})
    assert rejected.status_code == 400


def test_unknown_and_inactive_logins_run_dummy_argon2(client, monkeypatch):
    import backend.app.api.routes.auth as auth_routes

    calls: list[str] = []
    monkeypatch.setattr(
        auth_routes,
        "verify_dummy_password",
        lambda password: calls.append(password) or False,
    )

    missing = client.post(
        "/auth/login",
        json={"email": _unique_email("missing"), "password": "irrelevant-123"},
    )
    assert missing.status_code == 401
    assert missing.json() == {"detail": "Invalid email or password"}
    assert len(calls) == 1

    email = _unique_email("inactive")
    registration = client.post(
        "/auth/register",
        json={
            "organization_name": f"Inactive Org {uuid4().hex[:8]}",
            "email": email,
            "full_name": "Inactive User",
            "password": "strong-password-123",
        },
    )
    assert registration.status_code == 201

    db = _db()
    try:
        user = db.query(User).filter(User.email == email).one()
        user.is_active = 0
        db.commit()
    finally:
        db.close()

    inactive = client.post(
        "/auth/login",
        json={"email": email, "password": "strong-password-123"},
    )
    assert inactive.status_code == 401
    assert inactive.json() == {"detail": "Invalid email or password"}
    assert len(calls) == 2


def test_switch_organization_revokes_presented_refresh_token(client):
    email = _unique_email("switch")
    registration = client.post(
        "/auth/register",
        json={
            "organization_name": f"Switch Org {uuid4().hex[:8]}",
            "email": email,
            "full_name": "Switch User",
            "password": "strong-password-123",
        },
    )
    assert registration.status_code == 201
    registered = registration.json()
    old_access = registered["access_token"]
    old_refresh = registered["refresh_token"]
    user_id = registered["user"]["id"]

    db = _db()
    try:
        second = Organization(
            name=f"Second Org {uuid4().hex[:8]}",
            slug=f"second-{uuid4().hex[:8]}",
        )
        db.add(second)
        db.flush()
        db.add(
            OrganizationMembership(
                organization_id=second.id, user_id=user_id, role="viewer"
            )
        )
        db.commit()
        second_id = second.id
    finally:
        db.close()

    switched = client.post(
        "/auth/switch-organization",
        json={"organization_id": second_id},
        headers={"Authorization": f"Bearer {old_access}"},
    )
    assert switched.status_code == 200
    assert switched.json()["user"]["organization_id"] == second_id

    replay = client.post(
        "/auth/refresh", json={"refresh_token": old_refresh}
    )
    assert replay.status_code == 401


def test_viewer_denial_is_audited_without_sensitive_data(client):
    email = _unique_email("viewer")
    registration = client.post(
        "/auth/register",
        json={
            "organization_name": f"Viewer Org {uuid4().hex[:8]}",
            "email": email,
            "full_name": "Viewer User",
            "password": "strong-password-123",
        },
    )
    assert registration.status_code == 201
    body = registration.json()
    organization_id = body["user"]["organization_id"]

    db = _db()
    try:
        membership = (
            db.query(OrganizationMembership)
            .filter(OrganizationMembership.user_id == body["user"]["id"])
            .one()
        )
        membership.role = "viewer"
        db.commit()
    finally:
        db.close()

    denied = client.request(
        "DELETE",
        "/customers/1",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert denied.status_code == 403

    db = _db()
    try:
        row = (
            db.query(AuditLog)
            .filter(
                AuditLog.action == "access_denied",
                AuditLog.organization_id == organization_id,
            )
            .order_by(AuditLog.id.desc())
            .first()
        )
        assert row is not None
        details = json.loads(row.details)
        assert details["method"] == "DELETE"
        assert details["path"] == "/customers/1"
        assert details["actual_role"] == "viewer"
        assert details["required_roles"] == ["owner", "admin"]
        serialized = json.dumps(details)
        assert body["access_token"] not in serialized
        assert "password" not in serialized.lower()
    finally:
        db.close()


def test_rate_limit_audit_is_deduplicated(client, monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_AUTH_RATE_LIMIT_LOGIN", "1")
    monkeypatch.setenv("PROOFCHAIN_AUTH_RATE_LIMIT_WINDOW_SECONDS", "60")
    clear_memory_store()

    email = _unique_email("ratelimit")
    payload = {"email": email, "password": "wrong-password-123"}
    try:
        first = client.post("/auth/login", json=payload)
        assert first.status_code == 401

        second = client.post("/auth/login", json=payload)
        assert second.status_code == 429
        third = client.post("/auth/login", json=payload)
        assert third.status_code == 429

        db = _db()
        try:
            rows = (
                db.query(AuditLog)
                .filter(
                    AuditLog.action == "rate_limit_exceeded",
                    AuditLog.actor == "ip:testclient",
                )
                .count()
            )
            assert rows == 1
        finally:
            db.close()
    finally:
        clear_memory_store()


def test_suppression_key_uses_set_nx_semantics():
    clear_memory_store()
    try:
        store = get_shared_store()
        assert store.set_nx("wave0:test", 30, "1") is True
        assert store.set_nx("wave0:test", 30, "1") is False
    finally:
        clear_memory_store()
