
from sqlalchemy import Column, Integer, String, Numeric, Date, ForeignKey
from backend.app.database.session import Base


class Payment(Base):

    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)

    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)

    invoice_id = Column(
        Integer,
        ForeignKey("invoices.id"),
        nullable=False
    )

    payment_reference = Column(
        String(100),
        unique=True,
        nullable=False
    )

    payment_date = Column(Date, nullable=False)

    amount = Column(Numeric(12, 2), nullable=False)

    payment_method = Column(String(50), nullable=True)

    status = Column(String(30), default="Received")
