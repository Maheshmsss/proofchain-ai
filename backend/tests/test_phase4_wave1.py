"""Phase 4 Wave 1 tests: password policy, change flow, lockout and caps."""

import time
from uuid import uuid4

import pytest
from argon2 import PasswordHasher

from backend.app.api.dependencies import get_db
from backend.app.auth.password_policy import validate_password
from backend.app.auth.redis_store import clear_memory_store
from backend.app.auth.security import (
    create_token,
    hash_password,
    password_needs_rehash,
)
from backend.app.models.audit_log import AuditLog
from backend.main import app


def _unique_email(prefix: str = "wave1") -> str:
    return f"{prefix}-{uuid4().hex[:12]}@example.invalid"


def _register(client, email: str, password: str = "initial-password-123"):
    return client.post(
        "/auth/register",
        json={
            "organization_name": f"Wave One Org {uuid4().hex[:8]}",
            "email": email,
            "full_name": "Wave One User",
            "password": password,
        },
    )


def _db():
    return next(app.dependency_overrides[get_db]())


def test_password_policy_rejects_common_context_and_weak_secrets():
    for value in (
        "short",
        "            ",
        "password1234",
        "aaaaaaaaaaaa",
        "123456789012",
    ):
        with pytest.raises(ValueError):
            validate_password(value)

    with pytest.raises(ValueError):
        validate_password("alice12345678", email="alice@example.com")
    with pytest.raises(ValueError):
        validate_password("acmecorp12345", organization_name="Acme Corp")
    with pytest.raises(ValueError):
        validate_password("waveoneuser123", full_name="Wave One User")

    validate_password(
        "correct-horse-battery-42",
        email="user@example.com",
        organization_name="Example Corp",
        full_name="Example User",
    )


def test_registration_applies_password_policy(client):
    rejected = client.post(
        "/auth/register",
        json={
            "organization_name": f"Policy Org {uuid4().hex[:8]}",
            "email": _unique_email("policy"),
            "full_name": "Policy User",
            "password": "password1234",
        },
    )
    assert rejected.status_code == 422


def test_password_change_invalidates_sessions_and_audits(client):
    email = _unique_email("change")
    registration = _register(client, email)
    assert registration.status_code == 201
    body = registration.json()
    access = body["access_token"]
    refresh = body["refresh_token"]
    headers = {"Authorization": f"Bearer {access}"}

    wrong = client.post(
        "/auth/change-password",
        json={
            "current_password": "not-the-password-1",
            "new_password": "replacement-password-456",
        },
        headers=headers,
    )
    assert wrong.status_code == 400

    weak = client.post(
        "/auth/change-password",
        json={
            "current_password": "initial-password-123",
            "new_password": "short",
        },
        headers=headers,
    )
    assert weak.status_code == 422

    same = client.post(
        "/auth/change-password",
        json={
            "current_password": "initial-password-123",
            "new_password": "initial-password-123",
        },
        headers=headers,
    )
    assert same.status_code == 422

    changed = client.post(
        "/auth/change-password",
        json={
            "current_password": "initial-password-123",
            "new_password": "replacement-password-456",
        },
        headers=headers,
    )
    assert changed.status_code == 200
    assert "sign in again" in changed.json()["message"].lower()

    assert client.get("/auth/me", headers=headers).status_code == 401
    replay = client.post("/auth/refresh", json={"refresh_token": refresh})
    assert replay.status_code == 401

    relogin = client.post(
        "/auth/login",
        json={"email": email, "password": "replacement-password-456"},
    )
    assert relogin.status_code == 200

    db = _db()
    try:
        row = (
            db.query(AuditLog)
            .filter(
                AuditLog.action == "password_changed",
                AuditLog.actor == email,
            )
            .order_by(AuditLog.id.desc())
            .first()
        )
        assert row is not None
        assert "replacement-password-456" not in (row.details or "")
        assert "initial-password-123" not in (row.details or "")
    finally:
        db.close()


def test_login_lockout_backoff_is_shared_for_existing_and_missing_accounts(
    client, monkeypatch
):
    monkeypatch.setenv("PROOFCHAIN_AUTH_LOCKOUT_ENABLED", "yes")
    monkeypatch.setenv("PROOFCHAIN_AUTH_LOCKOUT_FAILURES", "2")
    monkeypatch.setenv("PROOFCHAIN_AUTH_LOCKOUT_HOURLY_FAILURES", "10")
    monkeypatch.setenv("PROOFCHAIN_AUTH_RATE_LIMIT_LOGIN", "100")
    clear_memory_store()
    try:
        email = _unique_email("lock")
        assert _register(client, email).status_code == 201

        for _ in range(2):
            failed = client.post(
                "/auth/login",
                json={"email": email, "password": "wrong-password-123"},
            )
            assert failed.status_code == 401

        blocked = client.post(
            "/auth/login",
            json={"email": email, "password": "initial-password-123"},
        )
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers

        again = client.post(
            "/auth/login",
            json={"email": email, "password": "initial-password-123"},
        )
        assert again.status_code == 429

        missing = _unique_email("lockmissing")
        for _ in range(2):
            assert (
                client.post(
                    "/auth/login",
                    json={"email": missing, "password": "wrong-password-123"},
                ).status_code
                == 401
            )
        missing_blocked = client.post(
            "/auth/login",
            json={"email": missing, "password": "wrong-password-123"},
        )
        assert missing_blocked.status_code == 429

        db = _db()
        try:
            throttles = (
                db.query(AuditLog)
                .filter(
                    AuditLog.action == "login_throttled",
                    AuditLog.actor == email,
                )
                .count()
            )
            assert throttles == 1
        finally:
            db.close()
    finally:
        clear_memory_store()


def test_absolute_refresh_session_cap_rejects_and_audits(client, monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_SESSION_ABSOLUTE_HOURS", "1")
    email = _unique_email("cap")
    registration = _register(client, email)
    assert registration.status_code == 201
    body = registration.json()
    user = body["user"]

    expired = create_token(
        user_id=user["id"],
        organization_id=user["organization_id"],
        role=user["role"],
        token_type="refresh",
        minutes=60 * 24 * 30,
        session_started_at=time.time() - 7200,
    )
    rejected = client.post("/auth/refresh", json={"refresh_token": expired})
    assert rejected.status_code == 401

    db = _db()
    try:
        row = (
            db.query(AuditLog)
            .filter(
                AuditLog.action == "session_expired",
                AuditLog.entity_id == user["id"],
            )
            .order_by(AuditLog.id.desc())
            .first()
        )
        assert row is not None
        assert "absolute" in (row.details or "")
    finally:
        db.close()


def test_password_rehash_detects_low_cost_hashes():
    current = hash_password("some-strong-password-123")
    assert password_needs_rehash(current) is False
    cheap = PasswordHasher(
        time_cost=1, memory_cost=8, parallelism=1, hash_len=16, salt_len=8
    ).hash("some-strong-password-123")
    assert password_needs_rehash(cheap) is True
