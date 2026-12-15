from backend.app.models.evidence_relationship import EvidenceRelationship
from backend.app.models.audit_log import AuditLog
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.auth.rate_limit import client_ip_from_request
from backend.app.reconciliation.evidence_graph_service import (
    create_evidence_relationship,
    get_evidence_connections
)
from backend.app.models.evidence import Evidence
from backend.app.schemas.evidence_graph import (
    EvidenceRelationshipVerificationRequest
)
from backend.app.schemas.phase5 import IntelligentSuggestionDecisionRequest
from backend.app.schemas.auth import UserResponse
from backend.app.services.audit_service import (
    audit_authorization_denied,
    create_audit_log,
)
from backend.app.services.evidence_matching_service import (
    apply_suggestion_decision,
    generate_intelligent_suggestions,
)
from sqlalchemy import func
from backend.app.reconciliation.evidence_consistency_service import (
    validate_evidence_relationship
)
from backend.app.reconciliation.evidence_suggestion_service import (
    suggest_evidence_relationships
)










router = APIRouter(
    prefix="/evidence-graph",
    tags=["Evidence Graph"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


class EvidenceRelationshipRequest(BaseModel):

    source_evidence_id: int = Field(gt=0)

    target_evidence_id: int = Field(gt=0)

    relationship_type: str = Field(min_length=1, max_length=100)

    confidence_score: Optional[float] = Field(
        default=None,
        ge=0,
        le=1
    )

    explanation: Optional[str] = None


@router.post("/relationships")
def create_relationship(
    request: EvidenceRelationshipRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    result = create_evidence_relationship(
        db=db,
        source_evidence_id=request.source_evidence_id,
        target_evidence_id=request.target_evidence_id,
        relationship_type=request.relationship_type,
        confidence_score=request.confidence_score,
        explanation=request.explanation,
        organization_id=current_user.organization_id,
        actor=current_user.email,
    )

    if result["status"] == "error":

        message = result["message"]

        if message in [
            "Source evidence was not found.",
            "Target evidence was not found."
        ]:
            raise HTTPException(
                status_code=404,
                detail=message
            )

        raise HTTPException(
            status_code=400,
            detail=message
        )

    return result



@router.get("/relationships")
def get_all_relationships(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    relationships = (
        db.query(EvidenceRelationship)
        .filter(EvidenceRelationship.organization_id == current_user.organization_id)
        .order_by(EvidenceRelationship.id.desc())
        .all()
    )

    results = []

    for relationship in relationships:

        source_evidence = (
            db.query(Evidence)
            .filter(Evidence.id == relationship.source_evidence_id,
                    Evidence.organization_id == current_user.organization_id)
            .first()
        )

        target_evidence = (
            db.query(Evidence)
            .filter(Evidence.id == relationship.target_evidence_id,
                    Evidence.organization_id == current_user.organization_id)
            .first()
        )

        results.append({
            "relationship_id": relationship.id,

            "source": {
                "evidence_id": relationship.source_evidence_id,
                "document_name": (
                    source_evidence.document_name
                    if source_evidence else None
                ),
                "document_category": (
                    source_evidence.document_category
                    if source_evidence else None
                )
            },

            "target": {
                "evidence_id": relationship.target_evidence_id,
                "document_name": (
                    target_evidence.document_name
                    if target_evidence else None
                ),
                "document_category": (
                    target_evidence.document_category
                    if target_evidence else None
                )
            },

            "relationship_type": relationship.relationship_type,
            "verification_status": relationship.verification_status,
            "confidence_score": (
                float(relationship.confidence_score)
                if relationship.confidence_score is not None
                else None
            ),
            "explanation": relationship.explanation,
            "created_at": (
                relationship.created_at.isoformat()
                if relationship.created_at
                else None
            ),

            "reviewed_at": (
                relationship.reviewed_at.isoformat()
                if relationship.reviewed_at
                else None
            )
        })

    return {
        "status": "success",
        "total_relationships": len(results),
        "relationships": results
    }


@router.patch("/relationships/{relationship_id}/verify")
def verify_evidence_relationship(
    relationship_id: int,
    request: EvidenceRelationshipVerificationRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    relationship = (
        db.query(EvidenceRelationship)
        .filter(EvidenceRelationship.id == relationship_id,
                EvidenceRelationship.organization_id == current_user.organization_id)
        .first()
    )

    if relationship is None:
        raise HTTPException(
            status_code=404,
            detail="Evidence relationship not found"
        )
    if relationship.verification_status == request.verification_status:
        return {
        "status": "success",
        "message": "Relationship already has this verification status",
        "relationship_id": relationship.id,
        "verification_status": relationship.verification_status
        }
    
    old_status = relationship.verification_status
    new_status = request.verification_status

    # Define allowed status transitions
    allowed_transitions = {
        "pending": ["verified", "rejected"],
        "verified": ["rejected"],
        "rejected": []
    }

    # Check whether the requested transition is allowed
    if new_status not in allowed_transitions.get(old_status, []):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Invalid status transition: "
                f"{old_status} -> {new_status}"
            )
        )
    
    relationship.verification_status = new_status

    relationship.reviewed_at = (
        func.now()
        if new_status in ("verified", "rejected")
        else None
    )

    create_audit_log(
        db=db,
        action="VERIFY",
        entity_type="EvidenceRelationship",
        entity_id=relationship.id,
        old_values={
            "verification_status": old_status
        },
        new_values={
            "verification_status": new_status
        },
        actor=current_user.email,
        details="Evidence relationship verification status updated",
        organization_id=current_user.organization_id,
    )

    db.commit()
    db.refresh(relationship)


    return {
        "status": "success",
        "message": "Evidence relationship verification status updated",
        "relationship_id": relationship.id,
        "verification_status": relationship.verification_status
    }

@router.get("/relationships/{relationship_id}/history")
def get_evidence_relationship_history(
    relationship_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    # Check whether the relationship exists
    relationship = (
        db.query(EvidenceRelationship)
        .filter(EvidenceRelationship.id == relationship_id,
                EvidenceRelationship.organization_id == current_user.organization_id)
        .first()
    )
    

    if relationship is None:
        raise HTTPException(
            status_code=404,
            detail="Evidence relationship not found"
        )

    # Retrieve its audit history
    audit_logs = (
        db.query(AuditLog)
        .filter(
            AuditLog.entity_type == "EvidenceRelationship",
            AuditLog.entity_id == relationship_id,
            AuditLog.action == "VERIFY"
            ,AuditLog.organization_id == current_user.organization_id
        )
        .order_by(AuditLog.id.desc())
        .all()
    )

    history = []

    for log in audit_logs:
        history.append({
            "audit_id": log.id,
            "relationship_id": log.entity_id,
            "action": log.action,
            "actor": log.actor,
            "old_values": (
                json.loads(log.old_values)
                if log.old_values else None
            ),
            "new_values": (
                json.loads(log.new_values)
                if log.new_values else None
            ),
            "details": log.details,
            "created_at": (
                log.created_at.isoformat()
                if log.created_at else None
            )
        })

    return {
        "status": "success",
        "relationship_id": relationship_id,
        "total_history_records": len(history),
        "history": history
    }

@router.get("/evidence/{evidence_id}/connections")
def get_evidence_graph_connections(
    evidence_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    result = get_evidence_connections(
        db=db,
        evidence_id=evidence_id,
        organization_id=current_user.organization_id,
    )

    if result["status"] == "error":
        raise HTTPException(
            status_code=404,
            detail=result["message"]
        )

    return result


@router.get("/relationships/{relationship_id}/validate")
def validate_relationship(
    relationship_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    result = validate_evidence_relationship(
        db=db,
        relationship_id=relationship_id,
        organization_id=current_user.organization_id,
    )

    if result["status"] == "error":
        raise HTTPException(
            status_code=404,
            detail=result["message"]
        )

    return result


@router.get("/suggestions")
def get_evidence_relationship_suggestions(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    return suggest_evidence_relationships(db, current_user.organization_id)


@router.get("/intelligent-suggestions")
def get_intelligent_evidence_suggestions(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    return generate_intelligent_suggestions(db, current_user.organization_id)


@router.post("/intelligent-suggestions/accept")
def accept_intelligent_suggestion(
    body: IntelligentSuggestionDecisionRequest,
    http_request: Request,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    if current_user.role.casefold() not in {"owner", "admin"}:
        audit_authorization_denied(
            db,
            organization_id=current_user.organization_id,
            actor=current_user.email,
            method=http_request.method,
            path=http_request.url.path,
            actual_role=current_user.role.casefold(),
            required_roles=("owner", "admin"),
            client_ip=client_ip_from_request(http_request),
        )
        raise HTTPException(status_code=403, detail="Owner or admin role required to confirm relationships")
    return apply_suggestion_decision(
        db=db,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        source_evidence_id=body.source_evidence_id,
        target_evidence_id=body.target_evidence_id,
        relationship_type=body.relationship_type,
        decision="CONFIRMED",
        confidence_score=body.confidence_score,
        explanation=body.explanation,
    )


@router.post("/intelligent-suggestions/reject")
def reject_intelligent_suggestion(
    body: IntelligentSuggestionDecisionRequest,
    http_request: Request,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    if current_user.role.casefold() not in {"owner", "admin"}:
        audit_authorization_denied(
            db,
            organization_id=current_user.organization_id,
            actor=current_user.email,
            method=http_request.method,
            path=http_request.url.path,
            actual_role=current_user.role.casefold(),
            required_roles=("owner", "admin"),
            client_ip=client_ip_from_request(http_request),
        )
        raise HTTPException(status_code=403, detail="Owner or admin role required to reject relationships")
    return apply_suggestion_decision(
        db=db,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        source_evidence_id=body.source_evidence_id,
        target_evidence_id=body.target_evidence_id,
        relationship_type=body.relationship_type,
        decision="REJECTED",
        confidence_score=body.confidence_score,
        explanation=body.explanation,
    )



@router.get("/relationships/search")
def search_evidence_relationships(
    verification_status: Optional[str] = None,
    relationship_type: Optional[str] = None,
    evidence_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    query = db.query(EvidenceRelationship).filter(
        EvidenceRelationship.organization_id == current_user.organization_id
    )

    if verification_status:
        if verification_status not in ["pending", "verified", "rejected"]:
            raise HTTPException(
                status_code=400,
                detail="Invalid verification status"
            )

        query = query.filter(
            EvidenceRelationship.verification_status == verification_status
        )

    if relationship_type:
        query = query.filter(
            EvidenceRelationship.relationship_type == relationship_type
        )

    if evidence_id is not None:
        if evidence_id <= 0:
            raise HTTPException(
                status_code=400,
                detail="Evidence ID must be greater than zero"
            )

        query = query.filter(
            (EvidenceRelationship.source_evidence_id == evidence_id) |
            (EvidenceRelationship.target_evidence_id == evidence_id)
        )

    relationships = query.order_by(
        EvidenceRelationship.id.desc()
    ).all()

    return {
        "status": "success",
        "total_relationships": len(relationships),
        "relationships": [
            {
                "relationship_id": item.id,
                "source_evidence_id": item.source_evidence_id,
                "target_evidence_id": item.target_evidence_id,
                "relationship_type": item.relationship_type,
                "verification_status": item.verification_status,
                "confidence_score": (
                    float(item.confidence_score)
                    if item.confidence_score is not None
                    else None
                ),
                "explanation": item.explanation
            }
            for item in relationships
        ]
    }

@router.get("/visualization")
def get_evidence_graph_visualization(
    verification_status: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    evidence_query = db.query(Evidence).filter(
        Evidence.organization_id == current_user.organization_id
    )
    relationship_query = db.query(EvidenceRelationship).filter(
        EvidenceRelationship.organization_id == current_user.organization_id
    )

    if verification_status:
        if verification_status not in ["pending", "verified", "rejected"]:
            raise HTTPException(
                status_code=400,
                detail="Invalid verification status"
            )

        relationship_query = relationship_query.filter(
            EvidenceRelationship.verification_status == verification_status
        )

    relationships = relationship_query.all()

    # Collect IDs of documents connected by these relationships.
    evidence_ids = set()

    for item in relationships:
        evidence_ids.add(item.source_evidence_id)
        evidence_ids.add(item.target_evidence_id)

    # Fetch all connected documents in one query.
    evidence_records = evidence_query.filter(
        Evidence.id.in_(evidence_ids)
    ).all() if evidence_ids else []

    nodes = [
        {
            "id": item.id,
            "document_name": item.document_name,
            "document_category": item.document_category
        }
        for item in evidence_records
    ]

    edges = [
        {
            "id": item.id,
            "source": item.source_evidence_id,
            "target": item.target_evidence_id,
            "relationship_type": item.relationship_type,
            "verification_status": item.verification_status,
            "confidence_score": (
                float(item.confidence_score)
                if item.confidence_score is not None
                else None
            ),
            "explanation": item.explanation
        }
        for item in relationships
    ]

    return {
        "status": "success",
        "total_nodes": len(nodes),
        "total_edges": len(edges),
        "nodes": nodes,
        "edges": edges
    }
