
import json

from sqlalchemy.orm import Session

from backend.app.models.audit_log import AuditLog


def _organization_for_entity(db: Session, entity_type: str, entity_id: int | None):
    if entity_id is None:
        return None
    from backend.app.models.customer import Customer
    from backend.app.models.delivery import Delivery
    from backend.app.models.evidence import Evidence
    from backend.app.models.evidence_relationship import EvidenceRelationship
    from backend.app.models.invoice import Invoice
    from backend.app.models.payment import Payment
    from backend.app.models.purchase_order import PurchaseOrder

    models = {
        "Customer": Customer,
        "Delivery": Delivery,
        "Evidence": Evidence,
        "EvidenceRelationship": EvidenceRelationship,
        "Invoice": Invoice,
        "Payment": Payment,
        "PurchaseOrder": PurchaseOrder,
    }
    model = models.get(entity_type)
    if model is None or not hasattr(model, "organization_id"):
        return None
    return db.query(model.organization_id).filter(model.id == entity_id).scalar()


def audit_authorization_denied(
    db: Session,
    *,
    organization_id: int | None,
    actor: str,
    method: str,
    path: str,
    actual_role: str,
    required_roles: tuple[str, ...] | list[str],
    client_ip: str,
) -> None:
    """Record a rejected backend authorization attempt.

    Only non-sensitive request metadata is stored: method, path, role and the
    required roles. Tokens, passwords, bodies and query strings are never
    included. A failed audit write is rolled back so the caller still returns
    the original 403 instead of a 500.
    """
    details = json.dumps(
        {
            "method": method.upper(),
            "path": path,
            "actual_role": actual_role,
            "required_roles": list(required_roles),
            "client_ip": client_ip,
        }
    )
    try:
        db.add(
            AuditLog(
                organization_id=organization_id,
                actor=actor,
                action="access_denied",
                entity_type="Authorization",
                entity_id=None,
                details=details,
            )
        )
        db.commit()
    except Exception:
        db.rollback()


def create_audit_log(
    db: Session,
    action: str,
    entity_type: str,
    entity_id: int,
    old_values: dict | None = None,
    new_values: dict | None = None,
    actor: str = "Admin",
    details: str | None = None,
    organization_id: int | None = None,
):
    """
    Create an audit log whenever a record is created,
    updated, or deleted.
    """

    if organization_id is None:
        organization_id = _organization_for_entity(db, entity_type, entity_id)

    audit_log = AuditLog(
        organization_id=organization_id,
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
        old_values=json.dumps(old_values) if old_values is not None else None,
        new_values=json.dumps(new_values) if new_values is not None else None
    )

    db.add(audit_log)

    return audit_log
