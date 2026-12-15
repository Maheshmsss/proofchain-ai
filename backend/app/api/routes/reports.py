
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import date
from decimal import Decimal

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.models.invoice import Invoice
from backend.app.models.payment import Payment
from backend.app.models.customer import Customer
from backend.app.schemas.auth import UserResponse


router = APIRouter(
    prefix="/reports",
    tags=["Reports"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


# Get financial summary
@router.get("/summary")
def get_financial_summary(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    invoices = db.query(Invoice).filter(
        Invoice.organization_id == current_user.organization_id
    ).all()
    paid_by_invoice = dict(
        db.query(Payment.invoice_id, func.sum(Payment.amount))
        .filter(Payment.organization_id == current_user.organization_id)
        .group_by(Payment.invoice_id)
        .all()
    )
    total_invoice_amount = sum(
        (invoice.total_amount for invoice in invoices), Decimal("0")
    )
    total_payments = sum(
        (amount for amount in paid_by_invoice.values() if amount is not None),
        Decimal("0"),
    )
    outstanding_amount = sum(
        (
            max(invoice.total_amount - (paid_by_invoice.get(invoice.id) or Decimal("0")), Decimal("0"))
            for invoice in invoices
        ),
        Decimal("0"),
    )
    today = date.today()
    overdue_invoices = sum(
        1 for invoice in invoices
        if invoice.due_date < today
        and invoice.total_amount > (paid_by_invoice.get(invoice.id) or Decimal("0"))
    )
    pending_invoices = sum(1 for invoice in invoices if invoice.status == "Pending")
    partially_paid_invoices = sum(1 for invoice in invoices if invoice.status == "Partially Paid")

    return {
        "total_customers": db.query(func.count(Customer.id)).filter(
            Customer.organization_id == current_user.organization_id
        ).scalar() or 0,
        "total_invoices": len(invoices),
        "total_invoice_amount": float(total_invoice_amount),
        "total_payments_received": float(total_payments),
        "total_outstanding_amount": float(outstanding_amount),
        "overdue_invoices": overdue_invoices,
        "pending_invoices": pending_invoices,
        "partially_paid_invoices": partially_paid_invoices
    }
