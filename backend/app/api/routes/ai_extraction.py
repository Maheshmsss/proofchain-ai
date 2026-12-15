from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.auth.rate_limit import enforce_auth_rate_limit
from backend.app.models.evidence import Evidence
from backend.app.models.phase5 import StructuredExtraction
from backend.app.schemas.auth import UserResponse
from backend.app.schemas.phase5 import (
    StructuredExtractionRequest,
    StructuredExtractionResponse,
    StructuredExtractionReviewRequest,
)
from backend.app.services.document_ingestion_service import has_table
from backend.app.services.phase5_structured_extraction import (
    extract_structured_for_document,
    review_structured_extraction,
    serialize_structured_extraction,
)

router = APIRouter(
    prefix="/ai/extractions",
    tags=["AI Structured Extraction"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


@router.post("/{document_id}", response_model=StructuredExtractionResponse)
def run_structured_extraction(
    document_id: int,
    http_request: Request,
    body: StructuredExtractionRequest = StructuredExtractionRequest(),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    enforce_auth_rate_limit(
        action="ai",
        request=http_request,
        db=db,
        identifier=current_user.email,
    )
    return extract_structured_for_document(
        db=db,
        document_id=document_id,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        requested_type=body.document_type,
        use_llm=body.use_llm,
    )


@router.get("/{document_id}", response_model=list[StructuredExtractionResponse])
def get_structured_extractions(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    doc = (
        db.query(Evidence)
        .filter(
            Evidence.id == document_id,
            Evidence.organization_id == current_user.organization_id,
        )
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if not has_table(db, "structured_extractions"):
        return []
    rows = (
        db.query(StructuredExtraction)
        .filter(
            StructuredExtraction.document_id == document_id,
            StructuredExtraction.organization_id == current_user.organization_id,
        )
        .order_by(StructuredExtraction.id.desc())
        .all()
    )
    return [serialize_structured_extraction(row) for row in rows]


@router.put("/{extraction_id}/review", response_model=StructuredExtractionResponse)
def review_extraction(
    extraction_id: int,
    body: StructuredExtractionReviewRequest,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    return review_structured_extraction(
        db=db,
        extraction_id=extraction_id,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        confirmed_fields=body.confirmed_fields,
        decision=body.decision,
    )
