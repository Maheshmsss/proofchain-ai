
from datetime import date

from pydantic import BaseModel, ConfigDict, Field


# Common delivery fields
class DeliveryBase(BaseModel):

    delivery_number: str = Field(
        min_length=1,
        max_length=50
    )

    customer_id: int = Field(gt=0)

    purchase_order_id: int = Field(gt=0)

    delivery_date: date

    quantity_delivered: int = Field(gt=0)

    status: str = "Delivered"


# Schema for creating a delivery
class DeliveryCreate(DeliveryBase):
    pass


# Schema for returning delivery data
class DeliveryResponse(DeliveryBase):

    id: int

    model_config = ConfigDict(from_attributes=True)
