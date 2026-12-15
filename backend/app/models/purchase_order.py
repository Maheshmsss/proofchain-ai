
from sqlalchemy import Column, Integer, String, Numeric, Date, ForeignKey
from backend.app.database.session import Base


class PurchaseOrder(Base):

    __tablename__ = "purchase_orders"

    id = Column(Integer, primary_key=True, index=True)

    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)

    po_number = Column(String(50), unique=True, nullable=False)

    customer_id = Column(
        Integer,
        ForeignKey("customers.id"),
        nullable=False
    )

    po_date = Column(Date, nullable=False)

    total_amount = Column(Numeric(12, 2), nullable=False)

    total_quantity = Column(Numeric(12, 2), nullable=True)

    status = Column(String(30), default="Pending")
