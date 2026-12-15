from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.auth.rate_limit import (
    client_ip_from_request,
    enforce_auth_rate_limit,
)
from backend.app.schemas.auth import UserResponse
from backend.app.schemas.phase5 import SummaryGenerateRequest, SummaryReviewRequest
from backend.app.services.audit_service import audit_authorization_denied
from backend.app.services.ai_summary_service import (
    generate_document_summary,
    generate_invoice_evidence_or_investigation_summary,
    list_summaries,
    review_summary,
)

router = APIRouter(
    prefix="/ai/summaries",
    tags=["AI Summaries & Findings"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


@router.get("/")
def get_ai_summaries(
    summary_type: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    return list_summaries(
        db=db,
        organization_id=current_user.organization_id,
        summary_type=summary_type,
    )


@router.post("/document/{document_id}")
def create_document_summary(
    document_id: int,
    http_request: Request,
    body: SummaryGenerateRequest = SummaryGenerateRequest(),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    enforce_auth_rate_limit(
        action="ai",
        request=http_request,
        db=db,
        identifier=current_user.email,
    )
    return generate_document_summary(
        db=db,
        document_id=document_id,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        confirm_overwrite=body.confirm_overwrite,
    )


@router.post("/evidence/{invoice_id}")
def create_evidence_summary(
    invoice_id: int,
    http_request: Request,
    body: SummaryGenerateRequest = SummaryGenerateRequest(),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    enforce_auth_rate_limit(
        action="ai",
        request=http_request,
        db=db,
        identifier=current_user.email,
    )
    return generate_invoice_evidence_or_investigation_summary(
        db=db,
        invoice_id=invoice_id,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        summary_type="evidence",
        confirm_overwrite=body.confirm_overwrite,
    )


@router.post("/investigation/{invoice_id}")
def create_investigation_summary(
    invoice_id: int,
    http_request: Request,
    body: SummaryGenerateRequest = SummaryGenerateRequest(),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    enforce_auth_rate_limit(
        action="ai",
        request=http_request,
        db=db,
        identifier=current_user.email,
    )
    return generate_invoice_evidence_or_investigation_summary(
        db=db,
        invoice_id=invoice_id,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        summary_type="investigation",
        confirm_overwrite=body.confirm_overwrite,
    )


@router.patch("/{summary_id}/review")
def review_ai_summary(
    summary_id: int,
    body: SummaryReviewRequest,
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
        raise HTTPException(status_code=403, detail="Owner or admin role required")
    return review_summary(
        db=db,
        summary_id=summary_id,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        approve=body.approve,
    )
