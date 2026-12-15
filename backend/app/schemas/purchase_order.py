
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


# Common purchase order fields
class PurchaseOrderBase(BaseModel):

    po_number: str = Field(
        min_length=1,
        max_length=50
    )

    customer_id: int = Field(gt=0)

    po_date: date

    total_amount: Decimal = Field(gt=0)

    total_quantity: Decimal | None = Field(
        default=None,
        gt=0
    )

    status: str = "Pending"


# Schema for creating a purchase order
class PurchaseOrderCreate(PurchaseOrderBase):
    pass


# Schema for returning purchase order data
class PurchaseOrderResponse(PurchaseOrderBase):

    id: int

    model_config = ConfigDict(from_attributes=True)
