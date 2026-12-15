
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.models.purchase_order import PurchaseOrder
from backend.app.models.customer import Customer
from backend.app.models.delivery import Delivery
from backend.app.models.invoice import Invoice
from backend.app.models.evidence import Evidence
from backend.app.schemas.purchase_order import (
    PurchaseOrderCreate,
    PurchaseOrderResponse
)
from backend.app.schemas.auth import UserResponse
from backend.app.services.audit_service import create_audit_log


router = APIRouter(
    prefix="/purchase-orders",
    tags=["Purchase Orders"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


# Helper function to capture purchase order details
def get_purchase_order_values(purchase_order):

    return {
        "po_number": purchase_order.po_number,
        "customer_id": purchase_order.customer_id,
        "po_date": str(purchase_order.po_date),
        "total_amount": float(purchase_order.total_amount),
        "total_quantity": (
            float(purchase_order.total_quantity)
            if purchase_order.total_quantity is not None
            else None
        ),
        "status": purchase_order.status
    }


# Create a new purchase order
@router.post(
    "/",
    response_model=PurchaseOrderResponse,
    status_code=status.HTTP_201_CREATED
)
def create_purchase_order(
    po_data: PurchaseOrderCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    customer = db.query(Customer).filter(
        Customer.id == po_data.customer_id,
        Customer.organization_id == current_user.organization_id,
    ).first()

    if not customer:
        raise HTTPException(
            status_code=404,
            detail="Customer not found"
        )

    existing_po = db.query(PurchaseOrder).filter(
        PurchaseOrder.po_number == po_data.po_number,
        PurchaseOrder.organization_id == current_user.organization_id
    ).first()

    if existing_po:
        raise HTTPException(
            status_code=400,
            detail="Purchase order number already exists"
        )

    new_po = PurchaseOrder(
        po_number=po_data.po_number,
        organization_id=current_user.organization_id,
        customer_id=po_data.customer_id,
        po_date=po_data.po_date,
        total_amount=po_data.total_amount,
        total_quantity=po_data.total_quantity,
        status=po_data.status
    )

    try:
        db.add(new_po)

        db.flush()

        create_audit_log(
            db=db,
            action="CREATE",
            entity_type="PurchaseOrder",
            entity_id=new_po.id,
            new_values=get_purchase_order_values(new_po),
            actor=current_user.email,
            details=f"Created purchase order {new_po.po_number}",
            organization_id=current_user.organization_id,
        )

        db.commit()
        db.refresh(new_po)

        return new_po

    except Exception:
        db.rollback()
        raise


# Get all purchase orders
@router.get("/", response_model=list[PurchaseOrderResponse])
def get_purchase_orders(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    return db.query(PurchaseOrder).filter(PurchaseOrder.organization_id == current_user.organization_id).all()


# Get one purchase order by ID
@router.get("/{po_id}", response_model=PurchaseOrderResponse)
def get_purchase_order(
    po_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    purchase_order = db.query(PurchaseOrder).filter(
        PurchaseOrder.id == po_id,
        PurchaseOrder.organization_id == current_user.organization_id,
    ).first()

    if not purchase_order:
        raise HTTPException(
            status_code=404,
            detail="Purchase order not found"
        )

    return purchase_order


# Update an existing purchase order
@router.put(
    "/{po_id}",
    response_model=PurchaseOrderResponse
)
def update_purchase_order(
    po_id: int,
    po_data: PurchaseOrderCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    purchase_order = db.query(PurchaseOrder).filter(
        PurchaseOrder.id == po_id,
        PurchaseOrder.organization_id == current_user.organization_id,
    ).first()

    if not purchase_order:
        raise HTTPException(
            status_code=404,
            detail="Purchase order not found"
        )

    customer = db.query(Customer).filter(
        Customer.id == po_data.customer_id,
        Customer.organization_id == current_user.organization_id,
    ).first()

    if not customer:
        raise HTTPException(
            status_code=404,
            detail="Customer not found"
        )

    existing_po = db.query(PurchaseOrder).filter(
        PurchaseOrder.po_number == po_data.po_number,
        PurchaseOrder.id != po_id,
        PurchaseOrder.organization_id == current_user.organization_id
    ).first()

    if existing_po:
        raise HTTPException(
            status_code=400,
            detail="Purchase order number already exists"
        )

    old_values = get_purchase_order_values(purchase_order)

    try:
        purchase_order.po_number = po_data.po_number
        purchase_order.customer_id = po_data.customer_id
        purchase_order.organization_id = current_user.organization_id
        purchase_order.po_date = po_data.po_date
        purchase_order.total_amount = po_data.total_amount
        purchase_order.total_quantity = po_data.total_quantity
        purchase_order.status = po_data.status

        db.flush()

        new_values = get_purchase_order_values(purchase_order)

        create_audit_log(
            db=db,
            action="UPDATE",
            entity_type="PurchaseOrder",
            entity_id=purchase_order.id,
            old_values=old_values,
            new_values=new_values,
            actor=current_user.email,
            details=f"Updated purchase order {purchase_order.po_number}",
            organization_id=current_user.organization_id,
        )

        db.commit()
        db.refresh(purchase_order)

        return purchase_order

    except Exception:
        db.rollback()
        raise


# Delete an existing purchase order
@router.delete("/{po_id}")
def delete_purchase_order(
    po_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    purchase_order = db.query(PurchaseOrder).filter(
        PurchaseOrder.id == po_id,
        PurchaseOrder.organization_id == current_user.organization_id,
    ).first()

    if not purchase_order:
        raise HTTPException(
            status_code=404,
            detail="Purchase order not found"
        )

    if db.query(Delivery).filter(
        Delivery.purchase_order_id == po_id,
        Delivery.organization_id == current_user.organization_id,
    ).first():

        raise HTTPException(
            status_code=400,
            detail="Cannot delete purchase order because deliveries are linked to it"
        )

    if db.query(Invoice).filter(
        Invoice.purchase_order_id == po_id,
        Invoice.organization_id == current_user.organization_id,
    ).first():
        raise HTTPException(
            status_code=400,
            detail="Cannot delete purchase order because invoices are linked to it"
        )

    if db.query(Evidence).filter(
        Evidence.purchase_order_id == po_id,
        Evidence.organization_id == current_user.organization_id,
    ).first():
        raise HTTPException(
            status_code=400,
            detail="Cannot delete purchase order because evidence documents are linked to it"
        )

    old_values = get_purchase_order_values(purchase_order)

    try:
        create_audit_log(
            db=db,
            action="DELETE",
            entity_type="PurchaseOrder",
            entity_id=purchase_order.id,
            old_values=old_values,
            actor=current_user.email,
            details=f"Deleted purchase order {purchase_order.po_number}",
            organization_id=current_user.organization_id,
        )

        db.delete(purchase_order)

        db.commit()

        return {
            "message": "Purchase order deleted successfully",
            "purchase_order_id": po_id
        }

    except Exception:
        db.rollback()
        raise
