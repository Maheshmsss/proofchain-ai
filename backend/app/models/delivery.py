
from sqlalchemy import Column, Integer, String, Date, ForeignKey
from backend.app.database.session import Base


class Delivery(Base):

    __tablename__ = "deliveries"

    id = Column(Integer, primary_key=True, index=True)

    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)

    delivery_number = Column(String(50), unique=True, nullable=False)

    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)

    purchase_order_id = Column(
        Integer,
        ForeignKey("purchase_orders.id"),
        nullable=False
    )

    delivery_date = Column(Date, nullable=False)

    quantity_delivered = Column(Integer, nullable=False)

    status = Column(String(30), default="Delivered")
