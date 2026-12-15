
from pydantic import BaseModel, ConfigDict, Field


# Common customer fields
class CustomerBase(BaseModel):

    company_name: str = Field(
        min_length=1,
        max_length=150
    )

    email: str | None = None

    phone: str | None = None

    address: str | None = None


# Schema for creating a customer
class CustomerCreate(CustomerBase):
    pass


# Schema for returning customer data
class CustomerResponse(CustomerBase):

    id: int

    model_config = ConfigDict(from_attributes=True)
