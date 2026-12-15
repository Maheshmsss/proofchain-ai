
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.models.invoice import Invoice
from backend.app.models.payment import Payment
from backend.app.schemas.investigation import InvestigationResponse
from backend.app.schemas.auth import UserResponse


router = APIRouter(
    prefix="/investigations",
    tags=["Investigations"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


def calculate_investigation(invoice, db, organization_id: int):

    payments = db.query(Payment).filter(
        Payment.invoice_id == invoice.id,
        Payment.organization_id == organization_id,
    ).all()

    total_paid = sum(
        (payment.amount for payment in payments),
        Decimal("0")
    )

    outstanding = invoice.total_amount - total_paid

    return {
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "total_invoice_amount": invoice.total_amount,
        "total_paid_amount": total_paid,
        "outstanding_amount": outstanding,
        "payment_status": invoice.status
    }


# Get all invoice investigations
@router.get(
    "/",
    response_model=list[InvestigationResponse]
)
def get_investigations(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    invoices = db.query(Invoice).filter(
        Invoice.organization_id == current_user.organization_id
    ).all()

    results = []

    for invoice in invoices:

        result = calculate_investigation(invoice, db, current_user.organization_id)

        results.append(result)

    return results


# Investigate a specific invoice
@router.get(
    "/{invoice_id}",
    response_model=InvestigationResponse
)
def investigate_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):

    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id,
        Invoice.organization_id == current_user.organization_id,
    ).first()

    if invoice is None:
        raise HTTPException(
            status_code=404,
            detail="Invoice not found"
        )

    return calculate_investigation(invoice, db, current_user.organization_id)
