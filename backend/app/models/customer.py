
from sqlalchemy import Column, ForeignKey, Integer, String
from backend.app.database.session import Base


class Customer(Base):

    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)

    # Nullable for legacy rows until the reviewed ownership migration runs.
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)

    company_name = Column(String(150), nullable=False)

    email = Column(String(150), nullable=True)

    phone = Column(String(20), nullable=True)

    address = Column(String(300), nullable=True)
