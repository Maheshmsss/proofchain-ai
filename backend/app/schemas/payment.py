
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


# Common payment fields
class PaymentBase(BaseModel):

    invoice_id: int = Field(gt=0)

    payment_reference: str = Field(
        min_length=1,
        max_length=100
    )

    payment_date: date

    amount: Decimal = Field(gt=0)

    payment_method: str | None = None

    status: str = "Received"


# Schema for creating a payment
class PaymentCreate(PaymentBase):
    pass


# Schema for returning payment data
class PaymentResponse(PaymentBase):

    id: int

    model_config = ConfigDict(from_attributes=True)
