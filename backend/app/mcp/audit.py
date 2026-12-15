"""Secret-safe structured audit logging for ProofChain AI MCP server."""

from datetime import datetime, timezone
import json
import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from backend.app.core.config import get_mcp_log_level
from backend.app.services.audit_service import create_audit_log

logger = logging.getLogger("proofchain.mcp")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logger.addHandler(handler)
logger.setLevel(getattr(logging, get_mcp_log_level(), logging.INFO))

_SECRET_PATTERNS = (
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-_\.]+"),
    re.compile(r"(?i)(gsk_|sk-)[A-Za-z0-9\-_]+"),
    re.compile(r"(?i)(password|secret|token|api_key|pwd)\s*[=:]\s*['\"]?[^\s'\",;]+"),
)


def scrub_sensitive_text(text: str | None) -> str:
    cleaned = str(text or "")
    for pat in _SECRET_PATTERNS:
        cleaned = pat.sub("[REDACTED]", cleaned)
    return cleaned[:400]


def record_mcp_audit(
    *,
    db: Session | None,
    user_id: int | None,
    actor_email: str | None,
    organization_id: int | None,
    tool_name: str,
    operation_kind: str,
    decision: str,
    success: bool,
    duration_ms: float,
    error_category: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Emit structured MCP audit telemetry and persist AuditLog when DB session exists."""
    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "user_id": user_id,
        "actor": actor_email or "anonymous",
        "organization_id": organization_id,
        "tool_name": tool_name,
        "operation": operation_kind,
        "decision": decision,
        "success": success,
        "duration_ms": round(duration_ms, 2),
        "error_category": scrub_sensitive_text(error_category) if error_category else None,
    }
    if extra:
        payload["meta"] = {
            k: scrub_sensitive_text(str(v))
            for k, v in extra.items()
            if k.lower() not in {"token", "password", "secret", "authorization", "api_key"}
        }

    logger.info(json.dumps(payload, default=str))

    if db is None:
        return
    try:
        create_audit_log(
            db=db,
            action=f"MCP_{operation_kind.upper()}",
            entity_type="MCPTool",
            entity_id=None,
            new_values=payload,
            actor=actor_email or "anonymous",
            details=f"{tool_name}: {decision} ({'ok' if success else error_category or 'error'})",
            organization_id=organization_id,
        )
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
