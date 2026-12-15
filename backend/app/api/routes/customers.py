
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.models.customer import Customer
from backend.app.schemas.customer import CustomerCreate, CustomerResponse
from backend.app.services.audit_service import create_audit_log
from backend.app.schemas.auth import UserResponse


router = APIRouter(
    prefix="/customers",
    tags=["Customers"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


# Helper function to capture customer values
def get_customer_values(customer):
    return {
        "company_name": customer.company_name,
        "email": customer.email,
        "phone": customer.phone,
        "address": customer.address
    }


# Create a new customer
@router.post(
    "/",
    response_model=CustomerResponse,
    status_code=status.HTTP_201_CREATED
)
def create_customer(
    customer_data: CustomerCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    existing_customer = db.query(Customer).filter(
        Customer.company_name == customer_data.company_name,
        Customer.organization_id == current_user.organization_id,
    ).first()

    if existing_customer:
        raise HTTPException(
            status_code=400,
            detail="Customer already exists"
        )

    new_customer = Customer(
        company_name=customer_data.company_name,
        organization_id=current_user.organization_id,
        email=customer_data.email,
        phone=customer_data.phone,
        address=customer_data.address
    )

    try:
        db.add(new_customer)
        db.flush()

        create_audit_log(
            db=db,
            action="CREATE",
            entity_type="Customer",
            entity_id=new_customer.id,
            new_values=get_customer_values(new_customer),
            actor=current_user.email,
            details=f"Created customer {new_customer.company_name}",
            organization_id=current_user.organization_id,
        )

        db.commit()
        db.refresh(new_customer)

        return new_customer

    except Exception:
        db.rollback()
        raise


# Get all customers
@router.get("/", response_model=list[CustomerResponse])
def get_customers(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    return db.query(Customer).filter(Customer.organization_id == current_user.organization_id).all()


# Get one customer by ID
@router.get("/{customer_id}", response_model=CustomerResponse)
def get_customer(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    customer = db.query(Customer).filter(
        Customer.id == customer_id,
        Customer.organization_id == current_user.organization_id,
    ).first()

    if not customer:
        raise HTTPException(
            status_code=404,
            detail="Customer not found"
        )

    return customer


# Update an existing customer
@router.put(
    "/{customer_id}",
    response_model=CustomerResponse
)
def update_customer(
    customer_id: int,
    customer_data: CustomerCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    customer = db.query(Customer).filter(
        Customer.id == customer_id,
        Customer.organization_id == current_user.organization_id,
    ).first()

    if not customer:
        raise HTTPException(
            status_code=404,
            detail="Customer not found"
        )

    existing_customer = db.query(Customer).filter(
        Customer.company_name == customer_data.company_name,
        Customer.id != customer_id,
        Customer.organization_id == current_user.organization_id,
    ).first()

    if existing_customer:
        raise HTTPException(
            status_code=400,
            detail="Company name already exists"
        )

    try:
        old_values = get_customer_values(customer)

        customer.company_name = customer_data.company_name
        customer.organization_id = current_user.organization_id
        customer.email = customer_data.email
        customer.phone = customer_data.phone
        customer.address = customer_data.address

        db.flush()

        new_values = get_customer_values(customer)

        create_audit_log(
            db=db,
            action="UPDATE",
            entity_type="Customer",
            entity_id=customer.id,
            old_values=old_values,
            new_values=new_values,
            actor=current_user.email,
            details=f"Updated customer {customer.company_name}",
            organization_id=current_user.organization_id,
        )

        db.commit()
        db.refresh(customer)

        return customer

    except Exception:
        db.rollback()
        raise


# Delete an existing customer
@router.delete("/{customer_id}")
def delete_customer(
    customer_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    customer = db.query(Customer).filter(
        Customer.id == customer_id,
        Customer.organization_id == current_user.organization_id,
    ).first()

    if not customer:
        raise HTTPException(
            status_code=404,
            detail="Customer not found"
        )

    from backend.app.models.invoice import Invoice
    from backend.app.models.purchase_order import PurchaseOrder
    from backend.app.models.delivery import Delivery

    if db.query(Invoice).filter(
        Invoice.customer_id == customer_id,
        Invoice.organization_id == current_user.organization_id,
    ).first():
        raise HTTPException(
            status_code=400,
            detail="Cannot delete customer because invoices are linked to this customer"
        )

    if db.query(PurchaseOrder).filter(
        PurchaseOrder.customer_id == customer_id,
        PurchaseOrder.organization_id == current_user.organization_id,
    ).first():
        raise HTTPException(
            status_code=400,
            detail="Cannot delete customer because purchase orders are linked to this customer"
        )

    if db.query(Delivery).filter(
        Delivery.customer_id == customer_id,
        Delivery.organization_id == current_user.organization_id,
    ).first():
        raise HTTPException(
            status_code=400,
            detail="Cannot delete customer because deliveries are linked to this customer"
        )

    try:
        old_values = get_customer_values(customer)

        create_audit_log(
            db=db,
            action="DELETE",
            entity_type="Customer",
            entity_id=customer.id,
            old_values=old_values,
            actor=current_user.email,
            details=f"Deleted customer {customer.company_name}",
            organization_id=current_user.organization_id,
        )

        db.delete(customer)
        db.commit()

        return {
            "message": "Customer deleted successfully",
            "customer_id": customer_id
        }

    except Exception:
        db.rollback()
        raise
