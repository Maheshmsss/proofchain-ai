
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


# Investigation result for one invoice
class InvestigationResponse(BaseModel):

    invoice_id: int
    invoice_number: str

    total_invoice_amount: Decimal
    total_paid_amount: Decimal
    outstanding_amount: Decimal

    payment_status: str

    model_config = ConfigDict(from_attributes=True)
