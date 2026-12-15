
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    Text
)
from sqlalchemy.sql import func

from backend.app.database.session import Base


class Evidence(Base):

    __tablename__ = "evidence"

    id = Column(Integer, primary_key=True, index=True)

    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)

    # Link evidence to an invoice
    invoice_id = Column(
        Integer,
        ForeignKey("invoices.id"),
        nullable=True
    )

    # Link evidence to a purchase order
    purchase_order_id = Column(
        Integer,
        ForeignKey("purchase_orders.id"),
        nullable=True
    )

    document_name = Column(String(255), nullable=False)

    # File format: PDF, JPEG, PNG, XLSX, CSV
    document_type = Column(String(50), nullable=False)

    # Business category: invoice, purchase_order, etc.
    document_category = Column(
        String(50),
        nullable=True
    )

    file_path = Column(String(500), nullable=False)

    description = Column(Text, nullable=True)

    extracted_text = Column(Text, nullable=True)

    extracted_data = Column(Text, nullable=True)

    uploaded_at = Column(DateTime, server_default=func.now())
