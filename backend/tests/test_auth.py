from datetime import timedelta

import jwt
from fastapi import HTTPException
from starlette.requests import Request

from backend.app.auth.security import create_token, decode_token, hash_password, verify_password
from backend.app.api.routes.auth import require_business_role
from backend.app.api.dependencies import get_db
from backend.main import app
from backend.app.models.organization import Organization, OrganizationMembership, User
from backend.app.schemas.auth import UserResponse


def test_registration_creates_organization_and_owner(client, monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", "test-secret-" + "x" * 32)
    response = client.post(
        "/auth/register",
        json={
            "organization_name": "Alpha Organization",
            "email": "owner@alpha.example",
            "full_name": "Alpha Owner",
            "password": "strong-password-123",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["user"]["role"] == "owner"
    assert body["user"]["organization_id"] > 0
    assert body["access_token"]
    assert body["refresh_token"]


def test_password_hash_and_verification():
    password_hash = hash_password("strong-password-123")
    assert password_hash.startswith("$argon2")
    assert verify_password("strong-password-123", password_hash)
    assert not verify_password("wrong-password", password_hash)


def test_login_current_user_and_invalid_login(client, monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", "test-secret-" + "x" * 32)
    register = client.post(
        "/auth/register",
        json={
            "organization_name": "Beta Organization",
            "email": "owner@beta.example",
            "full_name": "Beta Owner",
            "password": "strong-password-123",
        },
    )
    assert register.status_code == 201
    token = client.post(
        "/auth/login",
        json={"email": "owner@beta.example", "password": "strong-password-123"},
    )
    assert token.status_code == 200
    access_token = token.json()["access_token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "owner@beta.example"

    invalid = client.post(
        "/auth/login",
        json={"email": "owner@beta.example", "password": "wrong-password"},
    )
    assert invalid.status_code == 401


def test_multi_organization_login_requires_explicit_context(client, monkeypatch):
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", "test-secret-" + "x" * 32)
    register = client.post(
        "/auth/register",
        json={
            "organization_name": "Multi Organization User",
            "email": "multi@example.com",
            "full_name": "Multi User",
            "password": "strong-password-123",
        },
    )
    assert register.status_code == 201
    user_id = register.json()["user"]["id"]
    first_org_id = register.json()["user"]["organization_id"]
    session_generator = app.dependency_overrides[get_db]()
    db = next(session_generator)
    try:
        second_org = Organization(name="Second Organization", slug="second-organization")
        db.add(second_org)
        db.flush()
        db.add(OrganizationMembership(organization_id=second_org.id, user_id=user_id, role="viewer"))
        db.commit()
        ambiguous = client.post(
            "/auth/login",
            json={"email": "multi@example.com", "password": "strong-password-123"},
        )
        assert ambiguous.status_code == 409
        explicit = client.post(
            "/auth/login",
            json={
                "email": "multi@example.com",
                "password": "strong-password-123",
                "organization_id": first_org_id,
            },
        )
        assert explicit.status_code == 200
        assert explicit.json()["user"]["organization_id"] == first_org_id
    finally:
        db.close()


def test_jwt_validation_expiry_and_invalid_token(monkeypatch):
    secret = "test-secret-" + "x" * 32
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", secret)
    token = create_token(
        user_id=1,
        organization_id=2,
        role="owner",
        token_type="access",
        minutes=15,
    )
    claims = decode_token(token)
    assert claims["sub"] == "1"
    assert claims["org"] == 2

    expired = jwt.encode(
        {"sub": "1", "org": 2, "role": "owner", "type": "access", "exp": 1},
        secret,
        algorithm="HS256",
    )
    try:
        decode_token(expired)
    except jwt.ExpiredSignatureError:
        pass
    else:
        raise AssertionError("expired token was accepted")

    try:
        decode_token(token + "invalid")
    except jwt.InvalidTokenError:
        pass
    else:
        raise AssertionError("invalid token was accepted")


def test_business_routes_require_authentication(client):
    client.headers.pop("Authorization", None)
    protected_routes = [
        "/customers/",
        "/invoices/",
        "/payments/",
        "/purchase-orders/",
        "/deliveries/",
        "/documents/",
        "/evidence-graph/visualization",
        "/investigations/",
        "/reports/summary",
        "/audit-logs/",
        "/reconciliation/delivery-challan/1",
        "/missing-proof/1",
    ]
    for route in protected_routes:
        assert client.get(route).status_code == 401, route


def test_role_policy_blocks_viewer_mutations():
    request = Request({"type": "http", "method": "DELETE", "path": "/customers/1", "headers": []})
    viewer = UserResponse(id=1, email="viewer@example.com", full_name="Viewer", organization_id=1, role="viewer")
    try:
        require_business_role(request, viewer)
    except HTTPException as error:
        assert error.status_code == 403
    else:
        raise AssertionError("viewer mutation was accepted")


def test_role_policy_blocks_analyst_destructive_methods_and_allows_admin_owner():
    analyst = UserResponse(id=1, email="analyst@example.com", full_name="Analyst", organization_id=1, role="analyst")
    admin = UserResponse(id=2, email="admin@example.com", full_name="Admin", organization_id=1, role="admin")
    owner = UserResponse(id=3, email="owner@example.com", full_name="Owner", organization_id=1, role="owner")
    delete_request = Request({"type": "http", "method": "DELETE", "path": "/customers/1", "headers": []})
    put_request = Request({"type": "http", "method": "PUT", "path": "/customers/1", "headers": []})
    post_request = Request({"type": "http", "method": "POST", "path": "/customers/", "headers": []})
    for request in (delete_request, put_request):
        try:
            require_business_role(request, analyst)
        except HTTPException as error:
            assert error.status_code == 403
        else:
            raise AssertionError("analyst destructive operation was accepted")
    assert require_business_role(post_request, analyst) is analyst
    assert require_business_role(delete_request, admin) is admin
    assert require_business_role(delete_request, owner) is owner


def test_registration_validation_and_duplicates(client):
    payload = {
        "organization_name": "Validation Org",
        "email": "valid-owner@example.com",
        "full_name": "Valid Owner",
        "password": "strong-password-123",
    }
    assert client.post("/auth/register", json=payload).status_code == 201
    assert client.post("/auth/register", json=payload).status_code == 409
    assert (
        client.post(
            "/auth/register",
            json={**payload, "email": "other@example.com"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/auth/register",
            json={**payload, "organization_name": "   ", "email": "blank-org@example.com"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/auth/register",
            json={
                **payload,
                "organization_name": "Short Pass Org",
                "email": "short@example.com",
                "password": "short",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/auth/register",
            json={
                **payload,
                "organization_name": "Blank Pass Org",
                "email": "blankpass@example.com",
                "password": "            ",
            },
        ).status_code
        == 422
    )


def test_refresh_token_rotation_and_type_rejection(client, monkeypatch):
    secret = "test-secret-" + "x" * 32
    monkeypatch.setenv("PROOFCHAIN_JWT_SECRET", secret)
    reg = client.post(
        "/auth/register",
        json={
            "organization_name": "Refresh Org",
            "email": "refresh@example.com",
            "full_name": "Refresh Owner",
            "password": "strong-password-123",
        },
    )
    assert reg.status_code == 201
    body = reg.json()
    access_token = body["access_token"]
    refresh_token = body["refresh_token"]

    # Refresh token must not be accepted as an access token
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {refresh_token}"}).status_code
        == 401
    )
    # Access token must not be accepted by /auth/refresh
    assert client.post("/auth/refresh", json={"refresh_token": access_token}).status_code == 401

    refreshed = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert refreshed.status_code == 200
    new_body = refreshed.json()
    assert new_body["access_token"]
    assert new_body["refresh_token"] != refresh_token

    # Rotated refresh token cannot be reused
    assert client.post("/auth/refresh", json={"refresh_token": refresh_token}).status_code == 401

    # Expired refresh token is rejected
    expired_refresh = jwt.encode(
        {"sub": str(body["user"]["id"]), "org": body["user"]["organization_id"], "role": "owner", "type": "refresh", "exp": 1},
        secret,
        algorithm="HS256",
    )
    assert client.post("/auth/refresh", json={"refresh_token": expired_refresh}).status_code == 401


def test_logout_revokes_access_and_refresh_tokens(client):
    reg = client.post(
        "/auth/register",
        json={
            "organization_name": "Logout Org",
            "email": "logout@example.com",
            "full_name": "Logout Owner",
            "password": "strong-password-123",
        },
    )
    assert reg.status_code == 201
    access_token = reg.json()["access_token"]
    refresh_token = reg.json()["refresh_token"]
    headers = {"Authorization": f"Bearer {access_token}"}

    assert client.get("/auth/me", headers=headers).status_code == 200
    logout_res = client.post(
        "/auth/logout",
        json={"refresh_token": refresh_token},
        headers=headers,
    )
    assert logout_res.status_code == 200
    assert client.get("/auth/me", headers=headers).status_code == 401
    assert client.get("/customers/", headers=headers).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": refresh_token}).status_code == 401


def test_multi_organization_list_and_switch(client):
    reg = client.post(
        "/auth/register",
        json={
            "organization_name": "Primary Org",
            "email": "switcher@example.com",
            "full_name": "Switcher User",
            "password": "strong-password-123",
        },
    )
    assert reg.status_code == 201
    user_id = reg.json()["user"]["id"]
    first_org_id = reg.json()["user"]["organization_id"]
    first_token = reg.json()["access_token"]

    db = next(app.dependency_overrides[get_db]())
    try:
        second_org = Organization(name="Secondary Org", slug="secondary-org")
        third_org = Organization(name="Unauthorized Org", slug="unauthorized-org")
        db.add_all([second_org, third_org])
        db.flush()
        db.add(OrganizationMembership(organization_id=second_org.id, user_id=user_id, role="viewer"))
        db.commit()

        orgs_res = client.get("/auth/organizations", headers={"Authorization": f"Bearer {first_token}"})
        assert orgs_res.status_code == 200
        assert [o["organization_id"] for o in orgs_res.json()] == [first_org_id, second_org.id]

        # Unauthorized switch must be rejected with 403
        forbidden = client.post(
            "/auth/switch-organization",
            json={"organization_id": third_org.id},
            headers={"Authorization": f"Bearer {first_token}"},
        )
        assert forbidden.status_code == 403

        # Authorized switch returns tokens scoped to second_org with viewer role
        switched = client.post(
            "/auth/switch-organization",
            json={"organization_id": second_org.id},
            headers={"Authorization": f"Bearer {first_token}"},
        )
        assert switched.status_code == 200
        switched_body = switched.json()
        assert switched_body["user"]["organization_id"] == second_org.id
        assert switched_body["user"]["role"] == "viewer"

        # Old token was revoked on switch
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {first_token}"}).status_code == 401

        # Viewer role in second org cannot mutate
        new_headers = {"Authorization": f"Bearer {switched_body['access_token']}"}
        assert client.post("/customers/", json={"company_name": "Blocked"}, headers=new_headers).status_code == 403
    finally:
        db.close()


def test_inactive_user_rejected_across_auth_flows(client):
    reg = client.post(
        "/auth/register",
        json={
            "organization_name": "Deactivated Org",
            "email": "inactive@example.com",
            "full_name": "Inactive User",
            "password": "strong-password-123",
        },
    )
    assert reg.status_code == 201
    user_id = reg.json()["user"]["id"]
    access_token = reg.json()["access_token"]
    refresh_token = reg.json()["refresh_token"]

    db = next(app.dependency_overrides[get_db]())
    try:
        user = db.query(User).filter(User.id == user_id).one()
        user.is_active = 0
        db.commit()

        assert client.post(
            "/auth/login",
            json={"email": "inactive@example.com", "password": "strong-password-123"},
        ).status_code == 401
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {access_token}"}).status_code == 401
        assert client.post("/auth/refresh", json={"refresh_token": refresh_token}).status_code == 401
    finally:
        db.close()
