from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.auth.rate_limit import enforce_auth_rate_limit
from backend.app.rag.retrieval_service import (
    answer_evidence_question,
    delete_document_from_rag,
    index_document_for_rag,
)
from backend.app.schemas.auth import UserResponse
from backend.app.schemas.phase5 import RagQueryRequest, RagQueryResponse

router = APIRouter(
    prefix="/ai/search",
    tags=["AI Evidence Search (RAG)"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


@router.post("/index/{document_id}")
def index_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    return index_document_for_rag(
        db=db,
        document_id=document_id,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
    )


@router.post("/query", response_model=RagQueryResponse)
def search_evidence(
    body: RagQueryRequest,
    http_request: Request,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    enforce_auth_rate_limit(
        action="ai",
        request=http_request,
        db=db,
        identifier=current_user.email,
    )
    return answer_evidence_question(
        db=db,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        question=body.question,
        top_k=body.top_k,
        document_id=body.document_id,
    )


@router.delete("/index/{document_id}")
def delete_document_vectors_route(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    return delete_document_from_rag(
        db=db,
        document_id=document_id,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
    )
