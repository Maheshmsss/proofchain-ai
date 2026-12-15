
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.models.audit_log import AuditLog
from backend.app.schemas.auth import UserResponse


router = APIRouter(
    prefix="/audit-logs",
    tags=["Audit Logs"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


# Get all audit logs
@router.get("/")
def get_all_audit_logs(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    audit_logs = db.query(AuditLog).filter(
        AuditLog.organization_id == current_user.organization_id
    ).order_by(
        AuditLog.id.desc()
    ).all()

    return audit_logs


# Get audit logs by entity type
@router.get("/entity/{entity_type}")
def get_audit_logs_by_entity(
    entity_type: str,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    audit_logs = db.query(AuditLog).filter(
        AuditLog.entity_type == entity_type,
        AuditLog.organization_id == current_user.organization_id,
    ).order_by(
        AuditLog.id.desc()
    ).all()

    return audit_logs


# Get audit history for a particular record
@router.get("/{entity_type}/{entity_id}")
def get_audit_history(
    entity_type: str,
    entity_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    audit_logs = db.query(AuditLog).filter(
        AuditLog.entity_type == entity_type,
        AuditLog.entity_id == entity_id,
        AuditLog.organization_id == current_user.organization_id,
    ).order_by(
        AuditLog.id.desc()
    ).all()

    if not audit_logs:
        raise HTTPException(
            status_code=404,
            detail="No audit history found for this record"
        )

    return audit_logs
