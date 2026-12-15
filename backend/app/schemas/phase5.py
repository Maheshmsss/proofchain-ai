from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class DocumentIngestionStatusResponse(BaseModel):
    evidence_id: int
    document_name: str
    document_type: str
    document_category: str | None = None
    mime_type: str | None = None
    file_size: int | None = None
    sha256_checksum: str | None = None
    upload_status: str = "uploaded"
    processing_status: str = "uploaded"
    page_count: int | None = None
    retry_count: int = 0
    error_message: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class DocumentPageResponse(BaseModel):
    page_number: int
    extracted_text: str | None = None
    extraction_method: str
    confidence: float | None = None
    status: str
    error_message: str | None = None
    processed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class BatchUploadResponse(BaseModel):
    uploaded: list[dict[str, Any]]
    errors: list[dict[str, Any]]


class StructuredExtractionRequest(BaseModel):
    document_type: Literal["auto", "invoice", "purchase_order", "payment", "delivery", "delivery_challan"] = "auto"
    use_llm: bool = True


class StructuredExtractionReviewRequest(BaseModel):
    confirmed_fields: dict[str, Any]
    decision: Literal["confirmed", "rejected"] = "confirmed"


class StructuredExtractionResponse(BaseModel):
    id: int
    evidence_id: int
    document_type: str
    ai_extracted: dict[str, Any]
    user_confirmed: dict[str, Any] | None = None
    source_references: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = None
    model_name: str
    model_version: str
    status: str
    error_message: str | None = None
    confirmed_by: str | None = None
    confirmed_at: datetime | None = None
    created_at: datetime | None = None


class IntelligentSuggestionDecisionRequest(BaseModel):
    source_evidence_id: int = Field(gt=0)
    target_evidence_id: int = Field(gt=0)
    relationship_type: str = Field(min_length=1, max_length=100)
    confidence_score: float | None = Field(default=None, ge=0, le=1)
    explanation: str | None = None


class RagQueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=20)
    document_id: int | None = Field(default=None, gt=0)


class CitationResponse(BaseModel):
    document_id: int
    document_name: str
    page_number: int | None = None
    excerpt: str
    similarity_score: float
    preview_url: str


class RagQueryResponse(BaseModel):
    question: str
    answer: str
    grounded: bool
    model_name: str
    citations: list[CitationResponse]
    retrieved_chunks: int


class SummaryGenerateRequest(BaseModel):
    confirm_overwrite: bool = False


class SummaryReviewRequest(BaseModel):
    approve: bool = True


class AnomalyScanRequest(BaseModel):
    include_evidence_checks: bool = True


class AnomalyReviewRequest(BaseModel):
    status: Literal["dismissed", "resolved"]
    review_notes: str | None = Field(default=None, max_length=1000)


class AnomalyFindingResponse(BaseModel):
    id: int
    entity_type: str
    entity_id: int
    evidence_id: int | None = None
    rule_code: str
    severity: str
    title: str
    explanation: str
    evidence_refs: dict[str, Any] = Field(default_factory=dict)
    model_version: str
    status: str
    reviewed_by: str | None = None
    review_notes: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime | None = None


class EvaluationRunRequest(BaseModel):
    dataset_path: str | None = None
    top_k: int = Field(default=3, ge=1, le=10)
