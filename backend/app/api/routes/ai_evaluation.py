from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.auth.rate_limit import client_ip_from_request, enforce_auth_rate_limit
from backend.app.evaluation.ai_evaluation_service import (
    list_evaluation_runs,
    run_and_store_evaluation,
)
from backend.app.schemas.auth import UserResponse
from backend.app.schemas.phase5 import EvaluationRunRequest
from backend.app.services.audit_service import audit_authorization_denied

router = APIRouter(
    prefix="/ai/evaluation",
    tags=["AI Evaluation"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


def _require_admin_or_owner(
    user: UserResponse, request: Request, db: Session
) -> None:
    if user.role.casefold() not in {"owner", "admin"}:
        audit_authorization_denied(
            db,
            organization_id=user.organization_id,
            actor=user.email,
            method=request.method,
            path=request.url.path,
            actual_role=user.role.casefold(),
            required_roles=("owner", "admin"),
            client_ip=client_ip_from_request(request),
        )
        raise HTTPException(
            status_code=403,
            detail="Owner or admin role required for AI evaluation endpoints",
        )


@router.post("/run")
def run_ai_evaluation(
    http_request: Request,
    body: EvaluationRunRequest = EvaluationRunRequest(),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    _require_admin_or_owner(current_user, http_request, db)
    enforce_auth_rate_limit(
        action="ai",
        request=http_request,
        db=db,
        identifier=current_user.email,
    )
    return run_and_store_evaluation(
        db=db,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        dataset_path=body.dataset_path,
        top_k=body.top_k,
    )


@router.get("/runs")
def get_evaluation_runs(
    http_request: Request,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    _require_admin_or_owner(current_user, http_request, db)
    return list_evaluation_runs(db=db, organization_id=current_user.organization_id)
