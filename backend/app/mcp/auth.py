"""MCP authentication, RBAC, fail-closed token verification, and tenant context."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import os
import time
from typing import Any, Callable

from fastmcp.exceptions import ToolError
from fastmcp.server.auth import AccessToken, TokenVerifier
from fastmcp.server.dependencies import get_access_token, get_http_headers
from fastmcp.server.middleware import Middleware, MiddlewareContext
from sqlalchemy.orm import Session

from backend.app.auth.redis_store import SharedStoreUnavailableError
from backend.app.auth.security import RevokedTokenError, decode_token
from backend.app.core.config import (
    get_mcp_auth_enabled,
    get_mcp_max_request_size,
    is_production,
)
from backend.app.database import session as db_session
from backend.app.mcp.audit import record_mcp_audit
from backend.app.models.organization import OrganizationMembership, User

VALID_ROLES = {"viewer", "analyst", "admin", "owner"}
ANALYST_AND_ABOVE = {"analyst", "admin", "owner"}
ADMIN_AND_OWNER = {"admin", "owner"}

# Explicit per-tool and per-resource authorization matrix aligned with backend RBAC.
TOOL_PERMISSIONS: dict[str, set[str]] = {
    # Phase 6.2 Database read-only tools
    "list_customers": VALID_ROLES,
    "get_customer_details": VALID_ROLES,
    "list_invoices": VALID_ROLES,
    "get_invoice_details": VALID_ROLES,
    "list_purchase_orders": VALID_ROLES,
    "get_purchase_order_details": VALID_ROLES,
    "list_payments": VALID_ROLES,
    "get_payment_details": VALID_ROLES,
    "list_deliveries": VALID_ROLES,
    "get_delivery_details": VALID_ROLES,
    "get_financial_summary": VALID_ROLES,
    "get_evidence_summary": VALID_ROLES,
    # Phase 6.3 Document & evidence tools
    "search_documents": VALID_ROLES,
    "get_document_details": VALID_ROLES,
    "get_document_extraction": VALID_ROLES,
    "get_evidence_details": VALID_ROLES,
    "search_evidence": VALID_ROLES,
    "get_evidence_relationships": VALID_ROLES,
    "get_evidence_graph": VALID_ROLES,
    "get_document_processing_status": VALID_ROLES,
    # Phase 6.4 RAG tools
    "search_evidence_rag": ANALYST_AND_ABOVE,
    "search_document_rag": ANALYST_AND_ABOVE,
    "retrieve_relevant_chunks": VALID_ROLES,
    "get_rag_sources": VALID_ROLES,
    # Phase 6.5 AI intelligence tools
    "generate_evidence_summary": ANALYST_AND_ABOVE,
    "get_ai_findings": VALID_ROLES,
    "get_anomaly_detection_results": VALID_ROLES,
    "get_evidence_intelligence": VALID_ROLES,
    "get_extraction_results": VALID_ROLES,
    "get_ai_evaluation_results": ADMIN_AND_OWNER,
}

RESOURCE_PERMISSIONS: dict[str, set[str]] = {
    "proofchain://customers": VALID_ROLES,
    "proofchain://invoices": VALID_ROLES,
    "proofchain://purchase-orders": VALID_ROLES,
    "proofchain://evidence": VALID_ROLES,
    "proofchain://documents": VALID_ROLES,
    "proofchain://anomalies": VALID_ROLES,
}

PROMPT_PERMISSIONS: dict[str, set[str]] = {
    "invoice_analysis": VALID_ROLES,
    "evidence_analysis": VALID_ROLES,
    "financial_summary": VALID_ROLES,
    "document_review": VALID_ROLES,
    "anomaly_explanation": VALID_ROLES,
}


class MCPAuthenticationError(PermissionError):
    pass


class MCPAuthorizationError(PermissionError):
    pass


@dataclass(frozen=True)
class MCPCallerContext:
    user_id: int
    email: str
    full_name: str
    organization_id: int
    role: str
    jti: str | None = None
    exp: int | None = None


_caller_ctx_var: ContextVar[MCPCallerContext | None] = ContextVar("proofchain_mcp_caller", default=None)
_token_override_var: ContextVar[str | None] = ContextVar("proofchain_mcp_token_override", default=None)
_session_factory_override: Callable[[], Session] | None = None


def set_mcp_session_factory(factory: Callable[[], Session] | None) -> None:
    """Configure an optional session factory override (primarily for automated tests)."""
    global _session_factory_override
    _session_factory_override = factory


def open_mcp_db_session() -> Session:
    if _session_factory_override is not None:
        return _session_factory_override()
    if db_session.SessionLocal is None:
        db_session.get_engine()
    return db_session.SessionLocal()


@contextmanager
def mcp_auth_context(token: str):
    """Bind a Bearer JWT for in-process / stdio MCP execution (fail-closed if invalid)."""
    tok = _token_override_var.set(token)
    caller_tok = _caller_ctx_var.set(None)
    try:
        yield
    finally:
        _caller_ctx_var.reset(caller_tok)
        _token_override_var.reset(tok)


def get_current_mcp_caller() -> MCPCallerContext:
    caller = _caller_ctx_var.get()
    if caller is None:
        raise MCPAuthenticationError("Authentication required for MCP operation.")
    return caller


def authenticate_mcp_token(token: str, db: Session | None = None) -> MCPCallerContext:
    """Validate a JWT against Phase 4.1 security + active DB user & org membership."""
    if not token or not token.strip():
        raise MCPAuthenticationError("Missing authentication token.")
    cleaned = token.strip()
    if cleaned.lower().startswith("bearer "):
        cleaned = cleaned[7:].strip()
    if not cleaned:
        raise MCPAuthenticationError("Missing bearer token.")

    try:
        payload = decode_token(cleaned, expected_type="access", check_revocation=True)
        user_id = int(payload["sub"])
        org_id = int(payload["org"])
    except SharedStoreUnavailableError as err:
        raise MCPAuthenticationError("Token revocation service unavailable.") from err
    except RevokedTokenError as err:
        raise MCPAuthenticationError("Token has been revoked.") from err
    except RuntimeError as err:
        raise MCPAuthenticationError("Authentication validation unavailable.") from err
    except Exception as err:
        raise MCPAuthenticationError("Invalid or expired authentication token.") from err

    owns_session = db is None
    session = db or open_mcp_db_session()
    try:
        user = session.query(User).filter(User.id == user_id, User.is_active == 1).first()
        if not user:
            raise MCPAuthenticationError("User account is inactive or does not exist.")
        membership = (
            session.query(OrganizationMembership)
            .filter(
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.organization_id == org_id,
            )
            .first()
        )
        if not membership:
            raise MCPAuthorizationError("User does not belong to token organization.")
        return MCPCallerContext(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            organization_id=membership.organization_id,
            role=membership.role.casefold(),
            jti=payload.get("jti"),
            exp=int(payload["exp"]) if payload.get("exp") is not None else None,
        )
    finally:
        if owns_session:
            session.close()


def authorize_mcp_role(caller: MCPCallerContext, allowed_roles: set[str], action_name: str) -> None:
    if caller.role.casefold() not in allowed_roles:
        raise MCPAuthorizationError(
            f"Role '{caller.role}' is not authorized for '{action_name}'."
        )


def _extract_raw_token() -> str | None:
    override = _token_override_var.get()
    if override:
        return override

    try:
        access_tok = get_access_token()
        if access_tok and access_tok.token:
            return access_tok.token
    except Exception:
        pass

    try:
        headers = get_http_headers(include_all=False)
        auth_header = headers.get("authorization") or headers.get("Authorization")
        if auth_header:
            return auth_header
    except Exception:
        pass

    env_token = os.getenv("PROOFCHAIN_MCP_TOKEN", "").strip()
    if env_token:
        return env_token
    return None


class ProofChainTokenVerifier(TokenVerifier):
    """FastMCP HTTP/Streamable-HTTP bearer verifier backed by Phase 4.1 JWT + DB checks."""

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            caller = authenticate_mcp_token(token)
        except PermissionError:
            return None
        return AccessToken(
            token=token.strip(),
            client_id=str(caller.user_id),
            scopes=[caller.role, f"org:{caller.organization_id}"],
            expires_at=caller.exp,
            subject=caller.email,
            claims={
                "user_id": caller.user_id,
                "email": caller.email,
                "full_name": caller.full_name,
                "organization_id": caller.organization_id,
                "role": caller.role,
                "jti": caller.jti,
            },
        )


def _check_spoofed_org_argument(arguments: dict[str, Any] | None, caller: MCPCallerContext) -> None:
    if not arguments:
        return
    if "organization_id" in arguments and arguments["organization_id"] is not None:
        try:
            supplied = int(arguments["organization_id"])
        except (TypeError, ValueError) as err:
            raise MCPAuthorizationError("Invalid organization_id parameter.") from err
        if supplied != caller.organization_id:
            raise MCPAuthorizationError(
                "Cross-organization access denied: organization_id cannot be overridden."
            )


class ProofChainSecurityMiddleware(Middleware):
    """Enforces request size bounds, JWT + DB auth, RBAC, and safe audit logging."""

    def _authenticate_for_context(self) -> MCPCallerContext:
        if is_production() and not get_mcp_auth_enabled():
            raise MCPAuthenticationError("MCP authentication cannot be disabled in production.")
        raw_token = _extract_raw_token()
        if not raw_token:
            raise MCPAuthenticationError(
                "Missing Bearer JWT token. Authenticate via HTTP Authorization header or PROOFCHAIN_MCP_TOKEN."
            )
        return authenticate_mcp_token(raw_token)

    def _enforce_size_limit(self, message: Any) -> None:
        max_bytes = get_mcp_max_request_size()
        approx_size = len(repr(message).encode("utf-8", errors="ignore"))
        if approx_size > max_bytes:
            raise ToolError(f"MCP request exceeds max size limit ({max_bytes} bytes).")

    async def _run_guarded(
        self,
        *,
        operation_kind: str,
        target_name: str,
        allowed_roles: set[str] | None,
        arguments: dict[str, Any] | None,
        call_next,
        context: MiddlewareContext,
    ):
        started = time.perf_counter()
        self._enforce_size_limit(context.message)
        caller: MCPCallerContext | None = None
        db: Session | None = None
        try:
            db = open_mcp_db_session()
            raw_token = _extract_raw_token()
            if is_production() and not get_mcp_auth_enabled():
                raise MCPAuthenticationError("MCP authentication cannot be disabled in production.")
            if not raw_token:
                raise MCPAuthenticationError("Missing Bearer JWT token for MCP request.")
            caller = authenticate_mcp_token(raw_token, db=db)
            _check_spoofed_org_argument(arguments, caller)
            if allowed_roles is not None:
                authorize_mcp_role(caller, allowed_roles, target_name)

            tok_reset = _caller_ctx_var.set(caller)
            try:
                result = await call_next(context)
            finally:
                _caller_ctx_var.reset(tok_reset)

            duration_ms = (time.perf_counter() - started) * 1000.0
            record_mcp_audit(
                db=db,
                user_id=caller.user_id,
                actor_email=caller.email,
                organization_id=caller.organization_id,
                tool_name=target_name,
                operation_kind=operation_kind,
                decision="allow",
                success=True,
                duration_ms=duration_ms,
            )
            return result
        except PermissionError as err:
            duration_ms = (time.perf_counter() - started) * 1000.0
            record_mcp_audit(
                db=db,
                user_id=caller.user_id if caller else None,
                actor_email=caller.email if caller else None,
                organization_id=caller.organization_id if caller else None,
                tool_name=target_name,
                operation_kind=operation_kind,
                decision="deny",
                success=False,
                duration_ms=duration_ms,
                error_category=type(err).__name__,
            )
            raise ToolError(str(err)) from err
        except ToolError as err:
            duration_ms = (time.perf_counter() - started) * 1000.0
            record_mcp_audit(
                db=db,
                user_id=caller.user_id if caller else None,
                actor_email=caller.email if caller else None,
                organization_id=caller.organization_id if caller else None,
                tool_name=target_name,
                operation_kind=operation_kind,
                decision="error",
                success=False,
                duration_ms=duration_ms,
                error_category=str(err),
            )
            raise
        except Exception as err:
            duration_ms = (time.perf_counter() - started) * 1000.0
            record_mcp_audit(
                db=db,
                user_id=caller.user_id if caller else None,
                actor_email=caller.email if caller else None,
                organization_id=caller.organization_id if caller else None,
                tool_name=target_name,
                operation_kind=operation_kind,
                decision="error",
                success=False,
                duration_ms=duration_ms,
                error_category=type(err).__name__,
            )
            raise ToolError("MCP operation failed safely; see server logs.") from err
        finally:
            if db is not None:
                db.close()

    async def on_call_tool(self, context: MiddlewareContext, call_next):
        msg = context.message
        tool_name = getattr(msg, "name", "unknown_tool")
        allowed_roles = TOOL_PERMISSIONS.get(tool_name, ADMIN_AND_OWNER)
        arguments = getattr(msg, "arguments", None)
        return await self._run_guarded(
            operation_kind="tool_call",
            target_name=tool_name,
            allowed_roles=allowed_roles,
            arguments=arguments if isinstance(arguments, dict) else None,
            call_next=call_next,
            context=context,
        )

    async def on_read_resource(self, context: MiddlewareContext, call_next):
        msg = context.message
        uri = str(getattr(msg, "uri", "unknown_resource"))
        allowed_roles = RESOURCE_PERMISSIONS.get(uri, VALID_ROLES)
        return await self._run_guarded(
            operation_kind="resource_read",
            target_name=uri,
            allowed_roles=allowed_roles,
            arguments=None,
            call_next=call_next,
            context=context,
        )

    async def on_get_prompt(self, context: MiddlewareContext, call_next):
        msg = context.message
        prompt_name = getattr(msg, "name", "unknown_prompt")
        allowed_roles = PROMPT_PERMISSIONS.get(prompt_name, VALID_ROLES)
        return await self._run_guarded(
            operation_kind="prompt_get",
            target_name=prompt_name,
            allowed_roles=allowed_roles,
            arguments=None,
            call_next=call_next,
            context=context,
        )
