
from sqlalchemy import Column, ForeignKey, Integer, String, DateTime, Text
from sqlalchemy.sql import func

from backend.app.database.session import Base


class AuditLog(Base):

    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)

    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)

    actor = Column(String(150), nullable=False)

    action = Column(String(100), nullable=False)

    entity_type = Column(String(100), nullable=False)

    entity_id = Column(Integer, nullable=True)

    details = Column(Text, nullable=True)

    old_values = Column(Text, nullable=True)

    new_values = Column(Text, nullable=True)

    created_at = Column(
        DateTime,
        server_default=func.now()
    )
