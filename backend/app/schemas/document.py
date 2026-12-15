
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentBase(BaseModel):
    invoice_id: int | None = Field(default=None, gt=0)
    purchase_order_id: int | None = Field(default=None, gt=0)

    document_name: str = Field(min_length=1, max_length=255)
    document_type: str = Field(min_length=1, max_length=50)
    document_category: str | None = Field(default=None, max_length=50)
    file_path: str = Field(min_length=1, max_length=500)
    description: str | None = None


class DocumentCreate(DocumentBase):
    pass


class DocumentResponse(DocumentBase):
    id: int
    uploaded_at: datetime

    model_config = ConfigDict(from_attributes=True)
