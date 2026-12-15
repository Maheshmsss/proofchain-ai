
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.schemas.auth import UserResponse

from backend.app.reconciliation.reconciliation_service import (
    reconcile_delivery_challan_documents
)


router = APIRouter(
    prefix="/reconciliation",
    tags=["Reconciliation"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


@router.get("/delivery-challan/{purchase_order_id}")
def reconcile_delivery_challan(
    purchase_order_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    """
    Reconcile a Delivery Challan against its linked Purchase Order.
    """

    result = reconcile_delivery_challan_documents(
        db=db,
        purchase_order_id=purchase_order_id,
        organization_id=current_user.organization_id,
    )

    # Handle missing records
    if result.get("status") == "purchase_order_not_found":
        raise HTTPException(
            status_code=404,
            detail=result["message"]
        )

    if result.get("status") == "customer_not_found":
        raise HTTPException(
            status_code=404,
            detail=result["message"]
        )

    if result.get("status") == "missing_delivery_challan":
        raise HTTPException(
            status_code=404,
            detail=result["message"]
        )

    if result.get("status") == "missing_extracted_data":
        raise HTTPException(
            status_code=409,
            detail=result["message"]
        )

    if result.get("status") == "invalid_extracted_data":
        raise HTTPException(
            status_code=422,
            detail=result["message"]
        )

    return result
