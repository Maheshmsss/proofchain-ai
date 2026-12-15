
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.models.invoice import Invoice
from backend.app.models.customer import Customer
from backend.app.models.payment import Payment
from backend.app.models.evidence import Evidence
from backend.app.models.purchase_order import PurchaseOrder
from backend.app.schemas.invoice import InvoiceCreate, InvoiceResponse
from backend.app.schemas.auth import UserResponse
from backend.app.services.audit_service import create_audit_log


router = APIRouter(
    prefix="/invoices",
    tags=["Invoices"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


# Helper function to capture invoice values
def get_invoice_values(invoice):
    return {
        "invoice_number": invoice.invoice_number,
        "customer_id": invoice.customer_id,
        "purchase_order_id": invoice.purchase_order_id,
        "invoice_date": str(invoice.invoice_date),
        "due_date": str(invoice.due_date),
        "total_amount": float(invoice.total_amount),
        "status": invoice.status
    }


# Create a new invoice
@router.post(
    "/",
    response_model=InvoiceResponse,
    status_code=status.HTTP_201_CREATED
)
def create_invoice(
    invoice_data: InvoiceCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    customer = db.query(Customer).filter(
        Customer.id == invoice_data.customer_id,
        Customer.organization_id == current_user.organization_id,
    ).first()

    if not customer:
        raise HTTPException(
            status_code=404,
            detail="Customer not found"
        )

    purchase_order = None
    if invoice_data.purchase_order_id is not None:
        purchase_order = db.query(PurchaseOrder).filter(
            PurchaseOrder.id == invoice_data.purchase_order_id,
            PurchaseOrder.organization_id == current_user.organization_id,
        ).first()
        if not purchase_order:
            raise HTTPException(status_code=404, detail="Purchase order not found")
        if purchase_order.customer_id != invoice_data.customer_id:
            raise HTTPException(
                status_code=400,
                detail="Purchase order does not belong to this customer",
            )

    existing_invoice = db.query(Invoice).filter(
        Invoice.invoice_number == invoice_data.invoice_number,
        Invoice.organization_id == current_user.organization_id
    ).first()

    if existing_invoice:
        raise HTTPException(
            status_code=400,
            detail="Invoice number already exists"
        )

    new_invoice = Invoice(
        invoice_number=invoice_data.invoice_number,
        organization_id=current_user.organization_id,
        customer_id=invoice_data.customer_id,
        purchase_order_id=invoice_data.purchase_order_id,
        invoice_date=invoice_data.invoice_date,
        due_date=invoice_data.due_date,
        total_amount=invoice_data.total_amount,
        status=invoice_data.status
    )

    try:
        db.add(new_invoice)
        db.flush()

        create_audit_log(
            db=db,
            action="CREATE",
            entity_type="Invoice",
            entity_id=new_invoice.id,
            new_values=get_invoice_values(new_invoice),
            actor=current_user.email,
            details=f"Created invoice {new_invoice.invoice_number}",
            organization_id=current_user.organization_id,
        )

        db.commit()
        db.refresh(new_invoice)

        return new_invoice

    except Exception:
        db.rollback()
        raise


# Get all invoices
@router.get("/", response_model=list[InvoiceResponse])
def get_invoices(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    return db.query(Invoice).filter(Invoice.organization_id == current_user.organization_id).all()


# Get one invoice by ID
@router.get("/{invoice_id}", response_model=InvoiceResponse)
def get_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id,
        Invoice.organization_id == current_user.organization_id,
    ).first()

    if not invoice:
        raise HTTPException(
            status_code=404,
            detail="Invoice not found"
        )

    return invoice


# Update an existing invoice
@router.put(
    "/{invoice_id}",
    response_model=InvoiceResponse
)
def update_invoice(
    invoice_id: int,
    invoice_data: InvoiceCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id,
        Invoice.organization_id == current_user.organization_id,
    ).first()

    if not invoice:
        raise HTTPException(
            status_code=404,
            detail="Invoice not found"
        )

    customer = db.query(Customer).filter(
        Customer.id == invoice_data.customer_id,
        Customer.organization_id == current_user.organization_id,
    ).first()

    if not customer:
        raise HTTPException(
            status_code=404,
            detail="Customer not found"
        )

    purchase_order = None
    if invoice_data.purchase_order_id is not None:
        purchase_order = db.query(PurchaseOrder).filter(
            PurchaseOrder.id == invoice_data.purchase_order_id,
            PurchaseOrder.organization_id == current_user.organization_id,
        ).first()
        if not purchase_order:
            raise HTTPException(status_code=404, detail="Purchase order not found")
        if purchase_order.customer_id != invoice_data.customer_id:
            raise HTTPException(
                status_code=400,
                detail="Purchase order does not belong to this customer",
            )

    existing_invoice = db.query(Invoice).filter(
        Invoice.invoice_number == invoice_data.invoice_number,
        Invoice.id != invoice_id,
        Invoice.organization_id == current_user.organization_id
    ).first()

    if existing_invoice:
        raise HTTPException(
            status_code=400,
            detail="Invoice number already exists"
        )

    try:
        old_values = get_invoice_values(invoice)

        invoice.invoice_number = invoice_data.invoice_number
        invoice.customer_id = invoice_data.customer_id
        invoice.organization_id = current_user.organization_id
        invoice.purchase_order_id = invoice_data.purchase_order_id
        invoice.invoice_date = invoice_data.invoice_date
        invoice.due_date = invoice_data.due_date
        invoice.total_amount = invoice_data.total_amount
        invoice.status = invoice_data.status

        db.flush()

        new_values = get_invoice_values(invoice)

        create_audit_log(
            db=db,
            action="UPDATE",
            entity_type="Invoice",
            entity_id=invoice.id,
            old_values=old_values,
            new_values=new_values,
            actor=current_user.email,
            details=f"Updated invoice {invoice.invoice_number}",
            organization_id=current_user.organization_id,
        )

        db.commit()
        db.refresh(invoice)

        return invoice

    except Exception:
        db.rollback()
        raise


# Delete an existing invoice
@router.delete("/{invoice_id}")
def delete_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id,
        Invoice.organization_id == current_user.organization_id,
    ).first()

    if not invoice:
        raise HTTPException(
            status_code=404,
            detail="Invoice not found"
        )

    if db.query(Payment).filter(
        Payment.invoice_id == invoice_id,
        Payment.organization_id == current_user.organization_id,
    ).first():
        raise HTTPException(
            status_code=400,
            detail="Cannot delete invoice because payments are linked to this invoice"
        )

    if db.query(Evidence).filter(
        Evidence.invoice_id == invoice_id,
        Evidence.organization_id == current_user.organization_id,
    ).first():
        raise HTTPException(
            status_code=400,
            detail="Cannot delete invoice because evidence documents are linked to this invoice"
        )

    try:
        old_values = get_invoice_values(invoice)

        create_audit_log(
            db=db,
            action="DELETE",
            entity_type="Invoice",
            entity_id=invoice.id,
            old_values=old_values,
            actor=current_user.email,
            details=f"Deleted invoice {invoice.invoice_number}",
            organization_id=current_user.organization_id,
        )

        db.delete(invoice)
        db.commit()

        return {
            "message": "Invoice deleted successfully",
            "invoice_id": invoice_id
        }

    except Exception:
        db.rollback()
        raise
