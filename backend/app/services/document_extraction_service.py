from datetime import datetime, timezone
import json
import logging
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.models.evidence import Evidence
from backend.app.models.phase5 import DocumentMetadata, DocumentProcessingRun, ExtractedSection
from backend.app.services.audit_service import create_audit_log
from backend.app.services.document_ingestion_service import has_table, safe_document_path
from backend.app.services.phase5_extraction import (
    CorruptedOrEncryptedDocumentError,
    combine_sections,
    extract_sections,
)

logger = logging.getLogger(__name__)
EXTRACTOR_VERSION = "phase5-extractor-1.0"


def process_document_extraction(
    *,
    db: Session,
    document_id: int,
    organization_id: int,
    actor_email: str,
    is_retry: bool = False,
    upload_dir: Path | None = None,
) -> dict:
    """Extract page-level and category-structured content for an organization document."""
    document = (
        db.query(Evidence)
        .filter(Evidence.id == document_id, Evidence.organization_id == organization_id)
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    file_path = safe_document_path(document, upload_dir=upload_dir)
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Document file not found")

    has_meta = has_table(db, "document_metadata")
    has_runs = has_table(db, "document_processing_runs")
    has_sections = has_table(db, "extracted_sections")

    meta = None
    if has_meta:
        meta = (
            db.query(DocumentMetadata)
            .filter(
                DocumentMetadata.document_id == document.id,
                DocumentMetadata.organization_id == organization_id,
            )
            .first()
        )
        if meta:
            meta.lifecycle_status = "processing"

    run = None
    if has_runs:
        prev_attempts = (
            db.query(DocumentProcessingRun)
            .filter(
                DocumentProcessingRun.document_id == document.id,
                DocumentProcessingRun.organization_id == organization_id,
                DocumentProcessingRun.attempt > 0,
            )
            .count()
        )
        run = DocumentProcessingRun(
            organization_id=organization_id,
            document_id=document.id,
            status="processing",
            attempt=prev_attempts + 1,
            extractor_version=EXTRACTOR_VERSION,
            started_at=datetime.now(timezone.utc),
        )
        db.add(run)
        db.flush()

    try:
        extension = file_path.suffix.lower()
        sections = extract_sections(file_path)
        combined_text = combine_sections(sections)

        if has_sections:
            db.query(ExtractedSection).filter(
                ExtractedSection.document_id == document.id,
                ExtractedSection.organization_id == organization_id,
            ).delete(synchronize_session=False)
            for idx, section in enumerate(sections, start=1):
                page_num = section.page_number if section.page_number is not None else idx
                db.add(
                    ExtractedSection(
                        organization_id=organization_id,
                        document_id=document.id,
                        page_number=page_num,
                        extracted_text=section.text or "",
                        extraction_method=section.method
                        if section.status == "extracted"
                        else f"{section.method}_failed",
                        confidence=section.confidence,
                        source_reference=section.error_message or section.source_reference,
                    )
                )

        response_data: dict = {}

        if extension in {".xlsx", ".csv"}:
            from backend.app.document_processing.document_dispatcher import process_document

            extracted_result = process_document(str(file_path))
            if not extracted_result:
                raise HTTPException(status_code=422, detail="No readable content found in document")
            document.extracted_text = json.dumps(extracted_result, ensure_ascii=False, default=str)
            response_data["extracted_data"] = extracted_result
        else:
            if not combined_text and all(s.status == "failed" for s in sections):
                raise RuntimeError("All pages failed text/OCR extraction")
            if not combined_text:
                raise HTTPException(status_code=422, detail="No readable content found in document")

            document.extracted_text = combined_text
            category = (document.document_category or "other").lower()
            if category == "invoice":
                from backend.app.document_processing.invoice_pipeline import process_invoice_text

                invoice_result = process_invoice_text(combined_text)
                document.extracted_data = json.dumps(
                    invoice_result["invoice_data"], ensure_ascii=False
                )
                response_data["invoice_processing"] = invoice_result
            elif category == "purchase_order":
                from backend.app.document_processing.purchase_order_pipeline import (
                    process_purchase_order_text,
                )

                po_result = process_purchase_order_text(combined_text)
                document.extracted_data = json.dumps(po_result["po_data"], ensure_ascii=False)
                response_data["purchase_order_processing"] = po_result
            elif category == "delivery_challan":
                from backend.app.document_processing.delivery_challan_pipeline import (
                    process_delivery_challan_text,
                )

                challan_result = process_delivery_challan_text(combined_text)
                document.extracted_data = json.dumps(
                    challan_result["challan_data"], ensure_ascii=False
                )
                response_data["delivery_challan_processing"] = challan_result
            else:
                document.extracted_data = None
                response_data["message"] = (
                    f"Text extracted successfully. Structured extraction for '{category}' is available via /ai/extractions/{document.id}."
                )
            response_data["extracted_text"] = combined_text

        failed_pages = sum(1 for s in sections if s.status == "failed")
        if meta:
            meta.page_count = len(sections)
            meta.lifecycle_status = "processed"
        if run:
            run.status = "processed"
            run.finished_at = datetime.now(timezone.utc)
            if failed_pages:
                run.error_code = "PARTIAL_PAGE_OCR_FAILURE"
                run.error_message = f"{failed_pages} page(s) failed extraction"

        create_audit_log(
            db=db,
            action="RETRY_EXTRACT" if is_retry else "EXTRACT",
            entity_type="Evidence",
            entity_id=document.id,
            new_values={
                "document_category": document.document_category,
                "page_count": len(sections),
                "has_structured_data": bool(document.extracted_data),
            },
            actor=actor_email,
            details="Document content extracted",
            organization_id=organization_id,
        )

        db.commit()
        db.refresh(document)

        return {
            "document_id": document.id,
            "document_name": document.document_name,
            "document_category": document.document_category,
            "page_count": len(sections),
            "pages": [
                {
                    "page_number": s.page_number,
                    "extraction_method": s.method,
                    "confidence": s.confidence,
                    "status": s.status,
                    "error_message": s.error_message,
                }
                for s in sections
            ],
            **response_data,
        }

    except HTTPException as http_err:
        db.rollback()
        _record_extraction_failure(db, document_id, organization_id, actor_email, "HTTP_EXTRACTION_ERROR", str(http_err.detail))
        raise
    except CorruptedOrEncryptedDocumentError as doc_err:
        db.rollback()
        _record_extraction_failure(db, document_id, organization_id, actor_email, "CORRUPT_OR_ENCRYPTED", str(doc_err))
        raise HTTPException(status_code=422, detail=str(doc_err)) from doc_err
    except ValueError as val_err:
        db.rollback()
        _record_extraction_failure(db, document_id, organization_id, actor_email, "UNSUPPORTED_FORMAT", str(val_err))
        raise HTTPException(status_code=415, detail=str(val_err)) from val_err
    except Exception:
        db.rollback()
        logger.exception(
            "Document extraction failed for document_id=%s organization_id=%s",
            document_id,
            organization_id,
        )
        _record_extraction_failure(
            db,
            document_id,
            organization_id,
            actor_email,
            "EXTRACTION_FAILED",
            "Document extraction failed during processing",
        )
        raise HTTPException(
            status_code=500,
            detail="Document extraction failed. Check server logs for details.",
        )


def _record_extraction_failure(
    db: Session,
    document_id: int,
    organization_id: int,
    actor_email: str,
    error_code: str,
    safe_message: str,
) -> None:
    try:
        if has_table(db, "document_metadata"):
            meta = (
                db.query(DocumentMetadata)
                .filter(
                    DocumentMetadata.document_id == document_id,
                    DocumentMetadata.organization_id == organization_id,
                )
                .first()
            )
            if meta:
                meta.lifecycle_status = "failed"
        if has_table(db, "document_processing_runs"):
            prev_attempts = (
                db.query(DocumentProcessingRun)
                .filter(
                    DocumentProcessingRun.document_id == document_id,
                    DocumentProcessingRun.organization_id == organization_id,
                    DocumentProcessingRun.attempt > 0,
                )
                .count()
            )
            db.add(
                DocumentProcessingRun(
                    organization_id=organization_id,
                    document_id=document_id,
                    status="failed",
                    attempt=prev_attempts + 1,
                    error_code=error_code,
                    error_message=safe_message[:500],
                    extractor_version=EXTRACTOR_VERSION,
                    started_at=datetime.now(timezone.utc),
                    finished_at=datetime.now(timezone.utc),
                )
            )
        create_audit_log(
            db=db,
            action="EXTRACT_FAILED",
            entity_type="Evidence",
            entity_id=document_id,
            new_values={"error_code": error_code, "error": safe_message[:500]},
            actor=actor_email,
            details="Document extraction failed",
            organization_id=organization_id,
        )
        db.commit()
    except Exception:
        db.rollback()


def run_background_document_extraction(
    *,
    document_id: int,
    organization_id: int,
    actor_email: str,
    is_retry: bool = False,
    upload_dir: Path | None = None,
    bind=None,
) -> None:
    """Background-task wrapper opening an isolated database session."""
    from sqlalchemy.orm import sessionmaker
    from backend.app.database import session as db_session

    if bind is not None:
        session_cls = sessionmaker(autocommit=False, autoflush=False, bind=bind)
    else:
        db_session.get_engine()
        session_cls = db_session.SessionLocal
    if session_cls is None:
        return
    with session_cls() as db:
        try:
            process_document_extraction(
                db=db,
                document_id=document_id,
                organization_id=organization_id,
                actor_email=actor_email,
                is_retry=is_retry,
                upload_dir=upload_dir,
            )
        except Exception:
            logger.warning(
                "Background extraction finished with failure for document_id=%s org_id=%s",
                document_id,
                organization_id,
            )
