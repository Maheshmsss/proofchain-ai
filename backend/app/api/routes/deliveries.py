
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.models.delivery import Delivery
from backend.app.models.customer import Customer
from backend.app.models.purchase_order import PurchaseOrder
from backend.app.schemas.delivery import DeliveryCreate, DeliveryResponse
from backend.app.schemas.auth import UserResponse
from backend.app.services.audit_service import create_audit_log


router = APIRouter(
    prefix="/deliveries",
    tags=["Deliveries"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


# Helper function to capture delivery values
def get_delivery_values(delivery):
    return {
        "delivery_number": delivery.delivery_number,
        "customer_id": delivery.customer_id,
        "purchase_order_id": delivery.purchase_order_id,
        "delivery_date": str(delivery.delivery_date),
        "quantity_delivered": delivery.quantity_delivered,
        "status": delivery.status
    }


# Create a new delivery
@router.post(
    "/",
    response_model=DeliveryResponse,
    status_code=status.HTTP_201_CREATED
)
def create_delivery(
    delivery_data: DeliveryCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    customer = db.query(Customer).filter(
        Customer.id == delivery_data.customer_id,
        Customer.organization_id == current_user.organization_id,
    ).first()

    if not customer:
        raise HTTPException(
            status_code=404,
            detail="Customer not found"
        )

    purchase_order = db.query(PurchaseOrder).filter(
        PurchaseOrder.id == delivery_data.purchase_order_id,
        PurchaseOrder.organization_id == current_user.organization_id,
    ).first()

    if not purchase_order:
        raise HTTPException(
            status_code=404,
            detail="Purchase order not found"
        )

    if purchase_order.customer_id != delivery_data.customer_id:
        raise HTTPException(
            status_code=400,
            detail="Purchase order does not belong to this customer"
        )

    existing_delivery = db.query(Delivery).filter(
        Delivery.delivery_number == delivery_data.delivery_number,
        Delivery.organization_id == current_user.organization_id
    ).first()

    if existing_delivery:
        raise HTTPException(
            status_code=400,
            detail="Delivery number already exists"
        )

    new_delivery = Delivery(
        delivery_number=delivery_data.delivery_number,
        organization_id=current_user.organization_id,
        customer_id=delivery_data.customer_id,
        purchase_order_id=delivery_data.purchase_order_id,
        delivery_date=delivery_data.delivery_date,
        quantity_delivered=delivery_data.quantity_delivered,
        status=delivery_data.status
    )

    try:
        db.add(new_delivery)
        db.flush()

        create_audit_log(
            db=db,
            action="CREATE",
            entity_type="Delivery",
            entity_id=new_delivery.id,
            new_values=get_delivery_values(new_delivery),
            actor=current_user.email,
            details=f"Created delivery {new_delivery.delivery_number}",
            organization_id=current_user.organization_id,
        )

        db.commit()
        db.refresh(new_delivery)

        return new_delivery

    except Exception:
        db.rollback()
        raise


# Get all deliveries
@router.get("/", response_model=list[DeliveryResponse])
def get_deliveries(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    return db.query(Delivery).filter(Delivery.organization_id == current_user.organization_id).all()


# Get one delivery by ID
@router.get("/{delivery_id}", response_model=DeliveryResponse)
def get_delivery(
    delivery_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    delivery = db.query(Delivery).filter(
        Delivery.id == delivery_id,
        Delivery.organization_id == current_user.organization_id,
    ).first()

    if not delivery:
        raise HTTPException(
            status_code=404,
            detail="Delivery not found"
        )

    return delivery


# Update an existing delivery
@router.put(
    "/{delivery_id}",
    response_model=DeliveryResponse
)
def update_delivery(
    delivery_id: int,
    delivery_data: DeliveryCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    delivery = db.query(Delivery).filter(
        Delivery.id == delivery_id,
        Delivery.organization_id == current_user.organization_id,
    ).first()

    if not delivery:
        raise HTTPException(
            status_code=404,
            detail="Delivery not found"
        )

    customer = db.query(Customer).filter(
        Customer.id == delivery_data.customer_id,
        Customer.organization_id == current_user.organization_id,
    ).first()

    if not customer:
        raise HTTPException(
            status_code=404,
            detail="Customer not found"
        )

    purchase_order = db.query(PurchaseOrder).filter(
        PurchaseOrder.id == delivery_data.purchase_order_id,
        PurchaseOrder.organization_id == current_user.organization_id,
    ).first()

    if not purchase_order:
        raise HTTPException(
            status_code=404,
            detail="Purchase order not found"
        )

    if purchase_order.customer_id != delivery_data.customer_id:
        raise HTTPException(
            status_code=400,
            detail="Purchase order does not belong to this customer"
        )

    existing_delivery = db.query(Delivery).filter(
        Delivery.delivery_number == delivery_data.delivery_number,
        Delivery.id != delivery_id,
        Delivery.organization_id == current_user.organization_id
    ).first()

    if existing_delivery:
        raise HTTPException(
            status_code=400,
            detail="Delivery number already exists"
        )

    try:
        old_values = get_delivery_values(delivery)

        delivery.delivery_number = delivery_data.delivery_number
        delivery.customer_id = delivery_data.customer_id
        delivery.organization_id = current_user.organization_id
        delivery.purchase_order_id = delivery_data.purchase_order_id
        delivery.delivery_date = delivery_data.delivery_date
        delivery.quantity_delivered = delivery_data.quantity_delivered
        delivery.status = delivery_data.status

        db.flush()

        new_values = get_delivery_values(delivery)

        create_audit_log(
            db=db,
            action="UPDATE",
            entity_type="Delivery",
            entity_id=delivery.id,
            old_values=old_values,
            new_values=new_values,
            actor=current_user.email,
            details=f"Updated delivery {delivery.delivery_number}",
            organization_id=current_user.organization_id,
        )

        db.commit()
        db.refresh(delivery)

        return delivery

    except Exception:
        db.rollback()
        raise


# Delete an existing delivery
@router.delete("/{delivery_id}")
def delete_delivery(
    delivery_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    delivery = db.query(Delivery).filter(
        Delivery.id == delivery_id,
        Delivery.organization_id == current_user.organization_id,
    ).first()

    if not delivery:
        raise HTTPException(
            status_code=404,
            detail="Delivery not found"
        )

    try:
        old_values = get_delivery_values(delivery)

        create_audit_log(
            db=db,
            action="DELETE",
            entity_type="Delivery",
            entity_id=delivery.id,
            old_values=old_values,
            actor=current_user.email,
            details=f"Deleted delivery {delivery.delivery_number}",
            organization_id=current_user.organization_id,
        )

        db.delete(delivery)
        db.commit()

        return {
            "message": "Delivery deleted successfully",
            "delivery_id": delivery_id
        }

    except Exception:
        db.rollback()
        raise
