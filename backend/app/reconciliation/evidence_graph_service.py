
from sqlalchemy.orm import Session

from collections import deque

from backend.app.models.evidence import Evidence
from backend.app.models.evidence_relationship import EvidenceRelationship
from backend.app.services.audit_service import create_audit_log


ALLOWED_RELATIONSHIP_TYPES = {
    "invoice_matches_purchase_order",
    "delivery_challan_supports_invoice",
    "delivery_challan_confirms_purchase_order",
    "payment_settles_invoice",
    "credit_note_adjusts_invoice",
    "bank_transaction_supports_payment",
    "email_discusses_invoice",
    "agreement_governs_transaction"
}

def create_evidence_relationship(
    db: Session,
    source_evidence_id: int,
    target_evidence_id: int,
    relationship_type: str,
    confidence_score: float = None,
    explanation: str = None,
    organization_id: int | None = None,
    actor: str = "system",
) -> dict:

    # Step 1: Prevent a document from connecting to itself
    if source_evidence_id == target_evidence_id:
        return {
            "status": "error",
            "message": "A document cannot be related to itself."
        }

    if not relationship_type or not relationship_type.strip():
        return {
            "status": "error",
            "message": "Relationship type cannot be empty."
        }

    relationship_type = relationship_type.strip()
    if relationship_type not in ALLOWED_RELATIONSHIP_TYPES:
        return {
            "status": "error",
            "message": (
                f"Invalid relationship type. "
                f"Allowed types: {sorted(ALLOWED_RELATIONSHIP_TYPES)}"
            )
        }
    # Step 2: Validate confidence score
    if confidence_score is not None:
        if not 0 <= confidence_score <= 1:
            return {
                "status": "error",
                "message": "Confidence score must be between 0 and 1."
            }

    # Step 3: Check whether the source document exists
    source_evidence = (
        db.query(Evidence)
        .filter(Evidence.id == source_evidence_id, Evidence.organization_id == organization_id)
        .first()
    )

    if not source_evidence:
        return {
            "status": "error",
            "message": "Source evidence was not found."
        }

    # Step 4: Check whether the target document exists
    target_evidence = (
        db.query(Evidence)
        .filter(Evidence.id == target_evidence_id, Evidence.organization_id == organization_id)
        .first()
    )

    if not target_evidence:
        return {
            "status": "error",
            "message": "Target evidence was not found."
        }

    # Step 5: Check for an existing relationship
    existing_relationship = (
        db.query(EvidenceRelationship)
        .filter(
            EvidenceRelationship.source_evidence_id
            == source_evidence_id,
            EvidenceRelationship.target_evidence_id
            == target_evidence_id,
            EvidenceRelationship.relationship_type
            == relationship_type,
            EvidenceRelationship.organization_id == organization_id,
        )
        .first()
    )

    if existing_relationship:
        return {
            "status": "error",
            "message": "This relationship already exists."
        }

    # Step 6: Create the relationship
    relationship = EvidenceRelationship(
        source_evidence_id=source_evidence_id,
        target_evidence_id=target_evidence_id,
        organization_id=organization_id,
        relationship_type=relationship_type,
        confidence_score=confidence_score,
        explanation=explanation,
        verification_status="pending"
    )

    try:
        db.add(relationship)
        db.flush()
        create_audit_log(
            db=db,
            action="CREATE",
            entity_type="EvidenceRelationship",
            entity_id=relationship.id,
            new_values={
                "source_evidence_id": relationship.source_evidence_id,
                "target_evidence_id": relationship.target_evidence_id,
                "relationship_type": relationship.relationship_type,
                "verification_status": relationship.verification_status,
            },
            actor=actor,
            details="Evidence relationship created",
            organization_id=organization_id,
        )
        db.commit()
        db.refresh(relationship)

    except Exception:
        db.rollback()
        raise

    # Step 7: Return relationship details
    return {
        "status": "success",
        "relationship_id": relationship.id,
        "source_evidence_id": relationship.source_evidence_id,
        "target_evidence_id": relationship.target_evidence_id,
        "relationship_type": relationship.relationship_type,
        "confidence_score": (
            float(relationship.confidence_score)
            if relationship.confidence_score is not None
            else None
        ),
        "explanation": relationship.explanation,
        "verification_status": relationship.verification_status
    }





def get_evidence_connections(
    db: Session,
    evidence_id: int,
    organization_id: int,
) -> dict:

    starting_evidence = (
        db.query(Evidence)
        .filter(Evidence.id == evidence_id, Evidence.organization_id == organization_id)
        .first()
    )

    if not starting_evidence:
        return {
            "status": "error",
            "message": "Evidence was not found."
        }

    # Store: current evidence ID, evidence path, relationship path
    queue = deque([
        (evidence_id, [evidence_id], [])
    ])

    visited = {evidence_id}
    connections = []

    while queue:

        current_id, evidence_path, relationship_path = queue.popleft()

        relationships = (
            db.query(EvidenceRelationship)
            .filter(
                EvidenceRelationship.verification_status == "verified",
                EvidenceRelationship.organization_id == organization_id,
                (
                    (EvidenceRelationship.source_evidence_id == current_id)
                    |
                    (EvidenceRelationship.target_evidence_id == current_id)
                )
            )
            .all()
        )

        for relationship in relationships:

            if relationship.source_evidence_id == current_id:
                connected_id = relationship.target_evidence_id
            else:
                connected_id = relationship.source_evidence_id

            if connected_id in visited:
                continue

            connected_evidence = (
                db.query(Evidence)
                .filter(Evidence.id == connected_id, Evidence.organization_id == organization_id)
                .first()
            )

            if connected_evidence is None:
                continue

            visited.add(connected_id)

            # Build the complete path
            new_evidence_path = evidence_path + [connected_id]

            new_relationship_path = (
                relationship_path + [relationship.id]
            )

            queue.append((
                connected_id,
                new_evidence_path,
                new_relationship_path
            ))

            connections.append({
                "evidence_id": connected_evidence.id,
                "document_name": connected_evidence.document_name,
                "document_category": connected_evidence.document_category,

                "relationship_id": relationship.id,
                "relationship_type": relationship.relationship_type,
                "verification_status": relationship.verification_status,
                "confidence_score": (
                    float(relationship.confidence_score)
                    if relationship.confidence_score is not None
                    else None
                ),
                "explanation": relationship.explanation,

                # New path information
                "path": new_evidence_path,
                "relationship_ids": new_relationship_path
            })

    return {
        "status": "success",
        "starting_evidence_id": evidence_id,
        "total_connections": len(connections),
        "connections": connections
    }
