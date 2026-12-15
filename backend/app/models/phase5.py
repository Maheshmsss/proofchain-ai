"""Phase 5 persistence models.

These models are intentionally kept separate from legacy business records.  The
corresponding SQL Server migration is reviewed/generated separately and is not
executed by application startup.
"""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.sql import func

from backend.app.database.session import Base


class DocumentMetadata(Base):
    __tablename__ = "document_metadata"
    __table_args__ = (
        UniqueConstraint("document_id", name="uq_document_metadata_document"),
        UniqueConstraint("organization_id", "sha256_checksum", name="uq_document_metadata_org_checksum"),
    )
    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("evidence.id"), nullable=False, index=True)
    uploaded_by = Column(String(255), nullable=False)
    original_filename = Column(String(255), nullable=False)
    mime_type = Column(String(150), nullable=False)
    file_size = Column(Integer, nullable=False)
    sha256_checksum = Column(String(64), nullable=False, index=True)
    lifecycle_status = Column(String(30), nullable=False, default="uploaded", server_default="uploaded")
    page_count = Column(Integer, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class DocumentProcessingRun(Base):
    __tablename__ = "document_processing_runs"
    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("evidence.id"), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="pending", server_default="pending")
    attempt = Column(Integer, nullable=False, default=1, server_default="1")
    error_code = Column(String(80), nullable=True)
    error_message = Column(Text, nullable=True)
    extractor_version = Column(String(80), nullable=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class ExtractedSection(Base):
    __tablename__ = "extracted_sections"
    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("evidence.id"), nullable=False, index=True)
    page_number = Column(Integer, nullable=True)
    extracted_text = Column(Text, nullable=False)
    extraction_method = Column(String(40), nullable=False)
    confidence = Column(Numeric(5, 4), nullable=True)
    source_reference = Column(String(255), nullable=True)
    processing_timestamp = Column(DateTime, nullable=False, server_default=func.now())


class StructuredExtraction(Base):
    __tablename__ = "structured_extractions"
    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("evidence.id"), nullable=False, index=True)
    document_type = Column(String(40), nullable=False)
    payload_json = Column(Text, nullable=False)
    source_json = Column(Text, nullable=True)
    confidence = Column(Numeric(5, 4), nullable=True)
    extraction_model = Column(String(120), nullable=True)
    schema_version = Column(String(40), nullable=False, default="1", server_default="1")
    review_status = Column(String(20), nullable=False, default="pending", server_default="pending")
    reviewed_by = Column(String(255), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (UniqueConstraint("organization_id", "document_id", "chunk_hash", name="uq_document_chunk_hash"),)
    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("evidence.id"), nullable=False, index=True)
    page_number = Column(Integer, nullable=True)
    chunk_hash = Column(String(64), nullable=False)
    chunk_text = Column(Text, nullable=False)
    embedding_model = Column(String(255), nullable=False)
    embedding_dimension = Column(Integer, nullable=False)
    vector_key = Column(String(255), nullable=False, unique=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class AISummary(Base):
    __tablename__ = "ai_summaries"
    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("evidence.id"), nullable=True, index=True)
    summary_type = Column(String(40), nullable=False)
    summary_text = Column(Text, nullable=False)
    citations_json = Column(Text, nullable=False)
    model_name = Column(String(120), nullable=False)
    prompt_version = Column(String(40), nullable=False)
    approval_status = Column(String(20), nullable=False, default="ai_generated", server_default="ai_generated")
    generated_at = Column(DateTime, nullable=False, server_default=func.now())


class AnomalyFinding(Base):
    __tablename__ = "anomaly_findings"
    __table_args__ = (UniqueConstraint("organization_id", "finding_key", name="uq_anomaly_finding_key"),)
    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    finding_key = Column(String(255), nullable=False)
    severity = Column(String(20), nullable=False)
    explanation = Column(Text, nullable=False)
    source_json = Column(Text, nullable=False)
    rule_version = Column(String(80), nullable=False)
    status = Column(String(20), nullable=False, default="open", server_default="open")
    reviewed_by = Column(String(255), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    detected_at = Column(DateTime, nullable=False, server_default=func.now())


class AIEvaluationRun(Base):
    __tablename__ = "ai_evaluation_runs"
    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=True, index=True)
    dataset_version = Column(String(80), nullable=False)
    model_name = Column(String(120), nullable=True)
    embedding_model = Column(String(255), nullable=True)
    metrics_json = Column(Text, nullable=False)
    failed_cases_json = Column(Text, nullable=False)
    recommendations = Column(Text, nullable=True)
    evaluated_at = Column(DateTime, nullable=False, server_default=func.now())
