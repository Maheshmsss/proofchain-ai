
from sqlalchemy import Column, Integer, String, Numeric, Date, ForeignKey
from backend.app.database.session import Base


class Invoice(Base):

    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)

    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)

    invoice_number = Column(String(50), unique=True, nullable=False)

    customer_id = Column(
        Integer,
        ForeignKey("customers.id"),
        nullable=False
    )

    # Link invoice to its purchase order
    purchase_order_id = Column(
        Integer,
        ForeignKey("purchase_orders.id"),
        nullable=True
    )

    invoice_date = Column(Date, nullable=False)

    due_date = Column(Date, nullable=False)

    total_amount = Column(Numeric(12, 2), nullable=False)

    status = Column(String(30), default="Pending")
