from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.auth.rate_limit import (
    client_ip_from_request,
    enforce_auth_rate_limit,
)
from backend.app.schemas.auth import UserResponse
from backend.app.schemas.phase5 import (
    AnomalyFindingResponse,
    AnomalyReviewRequest,
    AnomalyScanRequest,
)
from backend.app.services.audit_service import audit_authorization_denied
from backend.app.services.anomaly_detection_service import (
    list_anomalies,
    review_anomaly,
    run_anomaly_scan,
)

router = APIRouter(
    prefix="/ai/anomalies",
    tags=["AI Anomaly Detection"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


@router.post("/scan")
def scan_anomalies(
    http_request: Request,
    body: AnomalyScanRequest = AnomalyScanRequest(),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    enforce_auth_rate_limit(
        action="ai",
        request=http_request,
        db=db,
        identifier=current_user.email,
    )
    return run_anomaly_scan(
        db=db,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        include_evidence_checks=body.include_evidence_checks,
    )


@router.get("/", response_model=list[AnomalyFindingResponse])
def get_anomalies(
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    return list_anomalies(
        db=db,
        organization_id=current_user.organization_id,
        status=status,
        severity=severity,
    )


@router.patch("/{finding_id}/review", response_model=AnomalyFindingResponse)
def review_anomaly_finding(
    finding_id: int,
    body: AnomalyReviewRequest,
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
    return review_anomaly(
        db=db,
        finding_id=finding_id,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        status=body.status,
        review_notes=body.review_notes,
    )
