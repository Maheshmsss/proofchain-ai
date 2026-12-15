
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.models.payment import Payment
from backend.app.models.invoice import Invoice
from backend.app.schemas.payment import PaymentCreate, PaymentResponse
from backend.app.schemas.auth import UserResponse
from backend.app.services.audit_service import create_audit_log


router = APIRouter(
    prefix="/payments",
    tags=["Payments"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


# Helper function to capture payment values
def get_payment_values(payment):
    return {
        "invoice_id": payment.invoice_id,
        "payment_reference": payment.payment_reference,
        "payment_date": str(payment.payment_date),
        "amount": float(payment.amount),
        "payment_method": payment.payment_method,
        "status": payment.status
    }


def _recalculate_invoice_status(db: Session, invoice: Invoice, actor: str) -> None:
    """Keep the invoice status consistent with its recorded payments.

    Payments are the source of truth for how much of an invoice has been
    settled; the stored status is a denormalised summary used by reports and
    the UI.  This runs inside the caller's transaction so the payment write,
    the status change and both audit entries commit or roll back together.
    """
    paid_total = (
        db.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(
            Payment.invoice_id == invoice.id,
            Payment.organization_id == invoice.organization_id,
        )
        .scalar()
    )
    paid_total = Decimal(str(paid_total or 0))
    invoice_total = Decimal(str(invoice.total_amount or 0))

    if paid_total <= 0:
        new_status = "Pending"
    elif invoice_total > 0 and paid_total >= invoice_total:
        new_status = "Paid"
    else:
        new_status = "Partially Paid"

    old_status = invoice.status
    if old_status == new_status:
        return

    invoice.status = new_status
    create_audit_log(
        db=db,
        action="UPDATE",
        entity_type="Invoice",
        entity_id=invoice.id,
        old_values={"status": old_status},
        new_values={"status": new_status, "paid_amount": float(paid_total)},
        actor=actor,
        details="Recalculated invoice status from recorded payments",
        organization_id=invoice.organization_id,
    )


# Create a new payment
@router.post(
    "/",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED
)
def create_payment(
    payment_data: PaymentCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    invoice = db.query(Invoice).filter(
        Invoice.id == payment_data.invoice_id,
        Invoice.organization_id == current_user.organization_id,
    ).first()

    if not invoice:
        raise HTTPException(
            status_code=404,
            detail="Invoice not found"
        )

    existing_payment = db.query(Payment).filter(
        Payment.payment_reference == payment_data.payment_reference,
        Payment.organization_id == current_user.organization_id
    ).first()

    if existing_payment:
        raise HTTPException(
            status_code=400,
            detail="Payment reference already exists"
        )

    new_payment = Payment(
        invoice_id=payment_data.invoice_id,
        organization_id=current_user.organization_id,
        payment_reference=payment_data.payment_reference,
        payment_date=payment_data.payment_date,
        amount=payment_data.amount,
        payment_method=payment_data.payment_method,
        status=payment_data.status
    )

    try:
        db.add(new_payment)
        db.flush()

        _recalculate_invoice_status(db, invoice, current_user.email)

        create_audit_log(
            db=db,
            action="CREATE",
            entity_type="Payment",
            entity_id=new_payment.id,
            new_values=get_payment_values(new_payment),
            actor=current_user.email,
            details=f"Created payment {new_payment.payment_reference}",
            organization_id=current_user.organization_id,
        )

        db.commit()
        db.refresh(new_payment)

        return new_payment

    except Exception:
        db.rollback()
        raise


# Get all payments
@router.get("/", response_model=list[PaymentResponse])
def get_payments(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    return db.query(Payment).filter(Payment.organization_id == current_user.organization_id).all()


# Get one payment by ID
@router.get("/{payment_id}", response_model=PaymentResponse)
def get_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    payment = db.query(Payment).filter(
        Payment.id == payment_id,
        Payment.organization_id == current_user.organization_id,
    ).first()

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Payment not found"
        )

    return payment


# Update an existing payment
@router.put(
    "/{payment_id}",
    response_model=PaymentResponse
)
def update_payment(
    payment_id: int,
    payment_data: PaymentCreate,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    payment = db.query(Payment).filter(
        Payment.id == payment_id,
        Payment.organization_id == current_user.organization_id,
    ).first()

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Payment not found"
        )

    invoice = db.query(Invoice).filter(
        Invoice.id == payment_data.invoice_id,
        Invoice.organization_id == current_user.organization_id,
    ).first()

    if not invoice:
        raise HTTPException(
            status_code=404,
            detail="Invoice not found"
        )

    existing_payment = db.query(Payment).filter(
        Payment.payment_reference == payment_data.payment_reference,
        Payment.id != payment_id,
        Payment.organization_id == current_user.organization_id
    ).first()

    if existing_payment:
        raise HTTPException(
            status_code=400,
            detail="Payment reference already exists"
        )

    previous_invoice = None
    if payment.invoice_id != payment_data.invoice_id:
        previous_invoice = db.query(Invoice).filter(
            Invoice.id == payment.invoice_id,
            Invoice.organization_id == current_user.organization_id,
        ).first()

    try:
        old_values = get_payment_values(payment)

        payment.invoice_id = payment_data.invoice_id
        payment.organization_id = current_user.organization_id
        payment.payment_reference = payment_data.payment_reference
        payment.payment_date = payment_data.payment_date
        payment.amount = payment_data.amount
        payment.payment_method = payment_data.payment_method
        payment.status = payment_data.status

        db.flush()

        if previous_invoice is not None:
            _recalculate_invoice_status(db, previous_invoice, current_user.email)
        _recalculate_invoice_status(db, invoice, current_user.email)

        new_values = get_payment_values(payment)

        create_audit_log(
            db=db,
            action="UPDATE",
            entity_type="Payment",
            entity_id=payment.id,
            old_values=old_values,
            new_values=new_values,
            actor=current_user.email,
            details=f"Updated payment {payment.payment_reference}",
            organization_id=current_user.organization_id,
        )

        db.commit()
        db.refresh(payment)

        return payment

    except Exception:
        db.rollback()
        raise


# Delete an existing payment
@router.delete("/{payment_id}")
def delete_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    payment = db.query(Payment).filter(
        Payment.id == payment_id,
        Payment.organization_id == current_user.organization_id,
    ).first()

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="Payment not found"
        )

    invoice = db.query(Invoice).filter(
        Invoice.id == payment.invoice_id,
        Invoice.organization_id == current_user.organization_id,
    ).first()

    try:
        old_values = get_payment_values(payment)

        create_audit_log(
            db=db,
            action="DELETE",
            entity_type="Payment",
            entity_id=payment.id,
            old_values=old_values,
            actor=current_user.email,
            details=f"Deleted payment {payment.payment_reference}",
            organization_id=current_user.organization_id,
        )

        db.delete(payment)
        db.flush()
        if invoice is not None:
            _recalculate_invoice_status(db, invoice, current_user.email)
        db.commit()

        return {
            "message": "Payment deleted successfully",
            "payment_id": payment_id
        }

    except Exception:
        db.rollback()
        raise
