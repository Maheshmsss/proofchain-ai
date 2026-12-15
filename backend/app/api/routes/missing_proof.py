
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.database.session import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.schemas.auth import UserResponse
from backend.app.reconciliation.missing_proof_service import (
    detect_missing_proof_for_purchase_order
)

router = APIRouter(
    prefix="/missing-proof",
    tags=["Missing Proof Detector"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


@router.get("/{purchase_order_id}")
def get_missing_proof_analysis(
    purchase_order_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    result = detect_missing_proof_for_purchase_order(
        db=db,
        purchase_order_id=purchase_order_id,
        organization_id=current_user.organization_id,
    )

    if result["status"] == "purchase_order_not_found":
        raise HTTPException(
            status_code=404,
            detail=result["message"]
        )

    return result
