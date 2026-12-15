
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
    Numeric,
    CheckConstraint,
    UniqueConstraint,
    func
)

from backend.app.database.session import Base


class EvidenceRelationship(Base):

    __tablename__ = "evidence_relationships"

    __table_args__ = (
        CheckConstraint(
            "source_evidence_id != target_evidence_id",
            name="ck_different_evidence_records"
        ),
        CheckConstraint(
            "confidence_score >= 0 AND confidence_score <= 1",
            name="ck_valid_confidence_score"
        ),
        UniqueConstraint(
            "source_evidence_id",
            "target_evidence_id",
            "relationship_type",
            name="uq_evidence_relationship"
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)

    source_evidence_id = Column(
        Integer,
        ForeignKey("evidence.id"),
        nullable=False
    )

    target_evidence_id = Column(
        Integer,
        ForeignKey("evidence.id"),
        nullable=False
    )

    relationship_type = Column(
        String(100),
        nullable=False
    )
    verification_status = Column(
    String(20),
    nullable=False,
    default="pending",
    server_default="pending"
    )

    confidence_score = Column(
        Numeric(4, 3),
        nullable=True
    )

    explanation = Column(
        Text,
        nullable=True
    )

    created_at = Column(
        DateTime,
        server_default=func.now(),
        nullable=False
    )

    reviewed_at = Column(
        DateTime,
        nullable=True
    )
