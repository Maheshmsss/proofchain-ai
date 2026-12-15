
from backend.app.database.session import Base

# Import all models so SQLAlchemy knows about their tables
from backend.app.models.customer import Customer
from backend.app.models.invoice import Invoice
from backend.app.models.purchase_order import PurchaseOrder
from backend.app.models.delivery import Delivery
from backend.app.models.payment import Payment
from backend.app.models.evidence import Evidence
from backend.app.models.audit_log import AuditLog
from backend.app.models.evidence_relationship import EvidenceRelationship
from backend.app.models.organization import Organization, OrganizationMembership, User
from backend.app.models.phase5 import (
    AIEvaluationRun,
    AISummary,
    AnomalyFinding,
    DocumentChunk,
    DocumentMetadata,
    DocumentProcessingRun,
    ExtractedSection,
    StructuredExtraction,
)
