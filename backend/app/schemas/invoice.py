
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


# Common invoice fields
class InvoiceBase(BaseModel):

    invoice_number: str = Field(
        min_length=1,
        max_length=50
    )

    customer_id: int = Field(gt=0)

    purchase_order_id: int | None = Field(default=None, gt=0)

    invoice_date: date

    due_date: date

    total_amount: Decimal = Field(gt=0)

    status: str = "Pending"


# Schema for creating an invoice
class InvoiceCreate(InvoiceBase):
    pass


# Schema for returning invoice data
class InvoiceResponse(InvoiceBase):

    id: int

    model_config = ConfigDict(from_attributes=True)
