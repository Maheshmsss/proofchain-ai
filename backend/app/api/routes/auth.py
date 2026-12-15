import re
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.auth.login_protection import (
    check_login_allowed,
    clear_login_failures,
    record_login_failure,
    should_audit_throttle,
)
from backend.app.auth.password_policy import validate_password
from backend.app.auth.rate_limit import client_ip_from_request, enforce_auth_rate_limit
from backend.app.auth.security import (
    RevokedTokenError,
    create_token,
    decode_token,
    hash_password,
    is_token_revoked,
    is_user_revoked_before,
    password_needs_rehash,
    revoke_token,
    revoke_user_tokens,
    verify_dummy_password,
    verify_password,
)
from backend.app.core.config import (
    get_cookie_samesite,
    get_cookie_secure,
    get_session_absolute_hours,
    get_session_idle_minutes,
)
from backend.app.models.organization import Organization, OrganizationMembership, User
from backend.app.models.audit_log import AuditLog
from backend.app.services.audit_service import audit_authorization_denied
from backend.app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    OrganizationMembershipResponse,
    RefreshRequest,
    RegisterRequest,
    SwitchOrganizationRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")
REFRESH_COOKIE_NAME = "proofchain_refresh_token"
REFRESH_COOKIE_MAX_AGE = 60 * 60 * 24 * 30


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=get_cookie_secure(),
        samesite=get_cookie_samesite(),
        max_age=REFRESH_COOKIE_MAX_AGE,
        path="/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/auth",
        secure=get_cookie_secure(),
        samesite=get_cookie_samesite(),
    )


def _slug(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    return normalized or "organization"


def _email(value: str) -> str:
    normalized = value.strip().casefold()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
        raise HTTPException(status_code=422, detail="A valid email address is required")
    return normalized


def _tokens(
    user: User,
    membership: OrganizationMembership,
    *,
    session_started_at: float | None = None,
) -> dict:
    session_start = (
        float(session_started_at) if session_started_at is not None else time.time()
    )
    return {
        "access_token": create_token(
            user_id=user.id,
            organization_id=membership.organization_id,
            role=membership.role,
            token_type="access",
            minutes=15,
        ),
        "refresh_token": create_token(
            user_id=user.id,
            organization_id=membership.organization_id,
            role=membership.role,
            token_type="refresh",
            minutes=60 * 24 * 30,
            session_started_at=session_start,
        ),
        "token_type": "bearer",
        "user": UserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            organization_id=membership.organization_id,
            role=membership.role,
        ),
    }


def _find_membership(db: Session, user_id: int, organization_id: int):
    return db.query(OrganizationMembership).filter(
        OrganizationMembership.user_id == user_id,
        OrganizationMembership.organization_id == organization_id,
    ).first()


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    request: RegisterRequest,
    http_request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    enforce_auth_rate_limit(action="register", request=http_request, db=db)
    email = _email(request.email)
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")

    slug = _slug(request.organization_name)
    if db.query(Organization).filter(Organization.slug == slug).first():
        raise HTTPException(status_code=409, detail="Organization name is already registered")

    try:
        organization = Organization(name=request.organization_name.strip(), slug=slug)
        user = User(
            email=email,
            full_name=request.full_name.strip(),
            password_hash=hash_password(request.password),
        )
        db.add_all([organization, user])
        db.flush()
        membership = OrganizationMembership(
            organization_id=organization.id, user_id=user.id, role="owner"
        )
        db.add(membership)
        db.add(
            AuditLog(
                organization_id=organization.id,
                actor=email,
                action="user_created",
                entity_type="User",
                entity_id=user.id,
                details="Initial organization owner registered",
            )
        )
        tokens = _tokens(user, membership)
        db.commit()
        db.refresh(user)
        db.refresh(membership)
        _set_refresh_cookie(response, tokens["refresh_token"])
        return tokens
    except RuntimeError as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception:
        db.rollback()
        raise


@router.post("/login", response_model=TokenResponse)
def login(
    request: LoginRequest,
    http_request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    normalized_email = _email(request.email)
    enforce_auth_rate_limit(
        action="login",
        request=http_request,
        db=db,
        identifier=normalized_email,
    )
    allowed, retry_after = check_login_allowed(normalized_email)
    if not allowed:
        if should_audit_throttle(normalized_email):
            try:
                db.add(
                    AuditLog(
                        organization_id=None,
                        actor=normalized_email,
                        action="login_throttled",
                        entity_type="Authentication",
                        entity_id=None,
                        details="Login throttled after repeated failures",
                    )
                )
                db.commit()
            except Exception:
                db.rollback()
        raise HTTPException(
            status_code=429,
            detail="Too many authentication requests. Please try again later.",
            headers={"Retry-After": str(max(1, int(retry_after)))},
        )
    user = db.query(User).filter(User.email == normalized_email).first()
    if not user or not user.is_active:
        # Run a real Argon2 verification against a fixed dummy hash so an
        # unknown/inactive email costs the same as a wrong password and cannot
        # be identified by response time.
        try:
            verify_dummy_password(request.password)
        except RuntimeError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        record_login_failure(normalized_email)
        db.add(
            AuditLog(
                organization_id=None,
                actor=normalized_email,
                action="login_failed",
                entity_type="Authentication",
                entity_id=None,
                details="Invalid credentials",
            )
        )
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")
    try:
        valid = verify_password(request.password, user.password_hash)
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if not valid:
        record_login_failure(normalized_email)
        db.add(
            AuditLog(
                organization_id=None,
                actor=normalized_email,
                action="login_failed",
                entity_type="Authentication",
                entity_id=None,
                details="Invalid credentials",
            )
        )
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid email or password")
    clear_login_failures(normalized_email)
    memberships = db.query(OrganizationMembership).filter(
        OrganizationMembership.user_id == user.id
    ).order_by(OrganizationMembership.organization_id).all()
    if not memberships:
        raise HTTPException(status_code=403, detail="User has no organization membership")
    if request.organization_id is None and len(memberships) > 1:
        raise HTTPException(
            status_code=409,
            detail="organization_id is required when the user belongs to multiple organizations",
        )
    membership = next(
        (item for item in memberships if request.organization_id in {None, item.organization_id}),
        None,
    )
    if membership is None:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    try:
        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(request.password)
            db.add(
                AuditLog(
                    organization_id=membership.organization_id,
                    actor=user.email,
                    action="password_rehash",
                    entity_type="User",
                    entity_id=user.id,
                    details="Password hash upgraded on successful login",
                )
            )
        tokens = _tokens(user, membership)
        db.add(
            AuditLog(
                organization_id=membership.organization_id,
                actor=user.email,
                action="login_success",
                entity_type="Authentication",
                entity_id=user.id,
                details="Successful login",
            )
        )
        db.commit()
        _set_refresh_cookie(response, tokens["refresh_token"])
        return tokens
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    http_request: Request,
    response: Response,
    request: RefreshRequest | None = Body(default=None),
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    db: Session = Depends(get_db),
):
    enforce_auth_rate_limit(action="refresh", request=http_request, db=db)
    token_value = (request.refresh_token if request else None) or refresh_cookie
    if not token_value:
        raise HTTPException(status_code=401, detail="Refresh token is required")

    try:
        payload = decode_token(
            token_value, expected_type="refresh", check_revocation=False
        )
        user_id = int(payload["sub"])
        organization_id = int(payload["org"])
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception as error:
        db.add(
            AuditLog(
                organization_id=None,
                actor=f"ip:{client_ip_from_request(http_request)}",
                action="refresh_failed",
                entity_type="Authentication",
                entity_id=None,
                details="Invalid or expired refresh token",
            )
        )
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token") from error

    now_ts = time.time()
    try:
        issued_at = float(
            payload.get("iat_ts")
            if payload.get("iat_ts") is not None
            else payload.get("iat")
        )
        session_start = float(payload["sst"]) if payload.get("sst") is not None else issued_at
    except (TypeError, ValueError, KeyError) as error:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token") from error

    role = str(payload.get("role", ""))
    absolute_hours = get_session_absolute_hours(role)
    idle_minutes = get_session_idle_minutes(role)
    expiry_reason = None
    if absolute_hours and now_ts - session_start > absolute_hours * 3600:
        expiry_reason = "absolute"
    elif idle_minutes and now_ts - issued_at > idle_minutes * 60:
        expiry_reason = "idle"
    if expiry_reason:
        try:
            db.add(
                AuditLog(
                    organization_id=organization_id,
                    actor=f"user:{user_id}",
                    action="session_expired",
                    entity_type="Authentication",
                    entity_id=user_id,
                    details=f"Refresh session rejected: {expiry_reason} limit",
                )
            )
            db.commit()
        except Exception:
            db.rollback()
        _clear_refresh_cookie(response)
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")

    try:
        jti = payload.get("jti")
        if is_token_revoked(jti):
            revoke_user_tokens(user_id)
            db.add(
                AuditLog(
                    organization_id=organization_id,
                    actor=f"user:{user_id}",
                    action="refresh_token_reuse_detected",
                    entity_type="Authentication",
                    entity_id=user_id,
                    details="Revoked refresh token reused; invalidated all active user sessions",
                )
            )
            db.commit()
            _clear_refresh_cookie(response)
            raise HTTPException(status_code=401, detail="Invalid or expired refresh token")
        issued_at = payload.get("iat_ts") if payload.get("iat_ts") is not None else payload.get("iat")
        if is_user_revoked_before(user_id, issued_at):
            raise RevokedTokenError("User session has been invalidated")
    except HTTPException:
        raise
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except RevokedTokenError as error:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token") from error

    user = db.query(User).filter(User.id == user_id, User.is_active == 1).first()
    membership = _find_membership(db, user_id, organization_id)
    if not user or not membership:
        raise HTTPException(status_code=401, detail="Invalid refresh token")
    try:
        revoke_token(payload.get("jti"), payload.get("exp"))
        tokens = _tokens(
            user, membership, session_started_at=session_start
        )
        _set_refresh_cookie(response, tokens["refresh_token"])
        return tokens
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> UserResponse:
    try:
        payload = decode_token(token)
        user_id = int(payload["sub"])
        organization_id = int(payload["org"])
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=401, detail="Invalid or expired access token") from error
    user = db.query(User).filter(User.id == user_id, User.is_active == 1).first()
    membership = _find_membership(db, user_id, organization_id)
    if not user or not membership:
        raise HTTPException(status_code=401, detail="Invalid or expired access token")
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        organization_id=membership.organization_id,
        role=membership.role,
    )


def require_business_role(
    request: Request,
    current_user: UserResponse = Depends(get_current_user),
    db: Session | None = Depends(get_db),
) -> UserResponse:
    """Apply a conservative backend RBAC policy to every business router.

    Reads are available to all members. Analysts may create/update analytical
    records, while destructive operations and relationship verification require
    an owner or admin. The policy is based on the authenticated token only.
    Denied attempts are audited without changing the 403 response.
    """
    role = current_user.role.casefold()
    required_roles: tuple[str, ...] = ()
    if request.method in {"PUT", "DELETE", "PATCH"}:
        required_roles = ("owner", "admin")
    elif request.method == "POST":
        required_roles = ("owner", "admin", "analyst")
    if required_roles and role not in required_roles:
        if db is not None and hasattr(db, "add"):
            audit_authorization_denied(
                db,
                organization_id=current_user.organization_id,
                actor=current_user.email,
                method=request.method,
                path=request.url.path,
                actual_role=role,
                required_roles=required_roles,
                client_ip=client_ip_from_request(request),
            )
        if required_roles == ("owner", "admin"):
            raise HTTPException(status_code=403, detail="Owner or admin role required")
        raise HTTPException(
            status_code=403, detail="Analyst, admin, or owner role required"
        )
    return current_user


@router.get("/me", response_model=UserResponse)
def me(current_user: UserResponse = Depends(get_current_user)):
    return current_user


@router.post("/change-password")
def change_password(
    request: ChangePasswordRequest,
    http_request: Request,
    response: Response,
    current_user: UserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_auth_rate_limit(
        action="password_change",
        request=http_request,
        db=db,
        identifier=current_user.email,
    )
    user = db.query(User).filter(
        User.id == current_user.id, User.is_active == 1
    ).first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired access token")
    try:
        valid = verify_password(request.current_password, user.password_hash)
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if not valid:
        db.add(
            AuditLog(
                organization_id=current_user.organization_id,
                actor=user.email,
                action="password_change_failed",
                entity_type="User",
                entity_id=user.id,
                details="Current password verification failed",
            )
        )
        db.commit()
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    if request.new_password == request.current_password:
        raise HTTPException(
            status_code=422,
            detail="New password must be different from the current password",
        )
    organization = db.query(Organization).filter(
        Organization.id == current_user.organization_id
    ).first()
    try:
        validate_password(
            request.new_password,
            email=user.email,
            organization_name=organization.name if organization else None,
            full_name=user.full_name,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    try:
        user.password_hash = hash_password(request.new_password)
        user.password_changed_at = datetime.now(timezone.utc).replace(tzinfo=None)
        # Revoke every access/refresh token issued before this change.
        revoke_user_tokens(user.id)
        db.add(
            AuditLog(
                organization_id=current_user.organization_id,
                actor=user.email,
                action="password_changed",
                entity_type="User",
                entity_id=user.id,
                details="Password changed; all existing sessions invalidated",
            )
        )
        db.commit()
    except RuntimeError as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception:
        db.rollback()
        raise
    _clear_refresh_cookie(response)
    return {"message": "Password changed. Please sign in again."}


@router.get("/organizations", response_model=list[OrganizationMembershipResponse])
def list_user_organizations(
    current_user: UserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(OrganizationMembership, Organization)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .filter(OrganizationMembership.user_id == current_user.id)
        .order_by(Organization.id.asc())
        .all()
    )
    return [
        OrganizationMembershipResponse(
            organization_id=org.id,
            organization_name=org.name,
            organization_slug=org.slug,
            role=membership.role,
        )
        for membership, org in rows
    ]


@router.post("/switch-organization", response_model=TokenResponse)
def switch_organization(
    request: SwitchOrganizationRequest,
    response: Response,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    token: str = Depends(oauth2_scheme),
    current_user: UserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    membership = _find_membership(db, current_user.id, request.organization_id)
    if not membership:
        raise HTTPException(status_code=403, detail="User is not a member of the requested organization")
    user = db.query(User).filter(User.id == current_user.id, User.is_active == 1).first()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired access token")
    try:
        access_payload = decode_token(token)
        revoke_token(access_payload.get("jti"), access_payload.get("exp"))
        # Revoke the refresh token this browser/client presented so a switch
        # does not leave a second live session family bound to the old
        # organization. Another user's cookie is never revoked (same rule as
        # logout).
        presented_refresh = request.refresh_token or refresh_cookie
        session_started_at = None
        if presented_refresh:
            try:
                refresh_payload = decode_token(
                    presented_refresh,
                    expected_type="refresh",
                    check_revocation=False,
                )
            except RuntimeError:
                raise
            except Exception:
                refresh_payload = None
            if refresh_payload and int(refresh_payload.get("sub", 0)) == current_user.id:
                revoke_token(refresh_payload.get("jti"), refresh_payload.get("exp"))
                try:
                    session_started_at = float(refresh_payload["sst"]) if refresh_payload.get("sst") is not None else None
                except (TypeError, ValueError):
                    session_started_at = None
        tokens = _tokens(user, membership, session_started_at=session_started_at)
        db.add(
            AuditLog(
                organization_id=membership.organization_id,
                actor=user.email,
                action="organization_switched",
                entity_type="Authentication",
                entity_id=user.id,
                details=f"Switched active organization to {membership.organization_id}",
            )
        )
        db.commit()
        _set_refresh_cookie(response, tokens["refresh_token"])
        return tokens
    except RuntimeError as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post("/logout")
def logout(
    response: Response,
    logout_request: LogoutRequest | None = Body(default=None),
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    token: str = Depends(oauth2_scheme),
    current_user: UserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        access_payload = decode_token(token)
        revoke_token(access_payload.get("jti"), access_payload.get("exp"))
        refresh_token_value = (
            logout_request.refresh_token if logout_request else None
        ) or refresh_cookie
        if refresh_token_value:
            try:
                refresh_payload = decode_token(
                    refresh_token_value,
                    expected_type="refresh",
                    check_revocation=False,
                )
            except RuntimeError:
                raise
            except Exception as error:
                raise HTTPException(status_code=401, detail="Invalid or expired refresh token") from error
            # A refresh cookie can belong to a different account when another user
            # signed in on the same browser. It is not part of this session, so it
            # must never be revoked here; the stale cookie is cleared below.
            if int(refresh_payload["sub"]) == current_user.id:
                revoke_token(refresh_payload.get("jti"), refresh_payload.get("exp"))

        if logout_request and logout_request.logout_all:
            revoke_user_tokens(current_user.id)

        db.add(
            AuditLog(
                organization_id=current_user.organization_id,
                actor=current_user.email,
                action="logout_all" if (logout_request and logout_request.logout_all) else "logout",
                entity_type="Authentication",
                entity_id=current_user.id,
                details="User logged out and token revoked",
            )
        )
        db.commit()
        _clear_refresh_cookie(response)
        return {"message": "Logged out successfully"}
    except HTTPException:
        db.rollback()
        raise
    except RuntimeError as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post("/logout-all")
def logout_all_sessions(
    response: Response,
    token: str = Depends(oauth2_scheme),
    current_user: UserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        access_payload = decode_token(token)
        revoke_token(access_payload.get("jti"), access_payload.get("exp"))
        revoke_user_tokens(current_user.id)
        db.add(
            AuditLog(
                organization_id=current_user.organization_id,
                actor=current_user.email,
                action="logout_all",
                entity_type="Authentication",
                entity_id=current_user.id,
                details="All active sessions invalidated for user",
            )
        )
        db.commit()
        _clear_refresh_cookie(response)
        return {"message": "All sessions invalidated successfully"}
    except RuntimeError as error:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(error)) from error
