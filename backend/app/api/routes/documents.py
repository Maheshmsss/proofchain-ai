import logging

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_db
from backend.app.api.routes.auth import get_current_user, require_business_role
from backend.app.core.config import UPLOAD_DIR
from backend.app.models.evidence import Evidence
from backend.app.models.invoice import Invoice
from backend.app.models.phase5 import DocumentMetadata, DocumentProcessingRun, ExtractedSection
from backend.app.models.purchase_order import PurchaseOrder
from backend.app.schemas.auth import UserResponse
from backend.app.schemas.document import DocumentResponse
from backend.app.schemas.phase5 import (
    BatchUploadResponse,
    DocumentIngestionStatusResponse,
    DocumentPageResponse,
)
from backend.app.services.audit_service import create_audit_log
from backend.app.services.document_extraction_service import (
    process_document_extraction,
    run_background_document_extraction,
)
from backend.app.services.document_ingestion_service import (
    ALLOWED_CATEGORIES,
    delete_document_and_artifacts,
    has_table,
    ingest_uploaded_file,
    safe_document_path,
)

logger = logging.getLogger(__name__)
_safe_document_path = safe_document_path

router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
    dependencies=[Depends(get_current_user), Depends(require_business_role)],
)


def _validate_document_associations(
    *,
    db: Session,
    organization_id: int,
    document_category: str,
    invoice_id: int | None,
    purchase_order_id: int | None,
) -> str:
    normalized_category = document_category.strip().lower()
    if normalized_category not in ALLOWED_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid document category")

    if invoice_id is None and purchase_order_id is None:
        raise HTTPException(
            status_code=400,
            detail="Provide an invoice_id or purchase_order_id",
        )

    invoice = None
    if invoice_id is not None:
        invoice = (
            db.query(Invoice)
            .filter(
                Invoice.id == invoice_id,
                Invoice.organization_id == organization_id,
            )
            .first()
        )
        if not invoice:
            raise HTTPException(status_code=404, detail="Invoice not found")

    purchase_order = None
    if purchase_order_id is not None:
        purchase_order = (
            db.query(PurchaseOrder)
            .filter(
                PurchaseOrder.id == purchase_order_id,
                PurchaseOrder.organization_id == organization_id,
            )
            .first()
        )
        if not purchase_order:
            raise HTTPException(status_code=404, detail="Purchase Order not found")

    if invoice is not None and purchase_order is not None:
        if invoice.customer_id != purchase_order.customer_id:
            raise HTTPException(
                status_code=400,
                detail="Invoice and Purchase Order belong to different customers",
            )
        if (
            invoice.purchase_order_id is not None
            and invoice.purchase_order_id != purchase_order.id
        ):
            raise HTTPException(
                status_code=400,
                detail="Purchase Order is not linked to this invoice",
            )

    return normalized_category


@router.post("/upload", response_model=DocumentResponse)
async def upload_document(
    invoice_id: int | None = Form(None),
    purchase_order_id: int | None = Form(None),
    document_category: str = Form(...),
    description: str = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    normalized_category = _validate_document_associations(
        db=db,
        organization_id=current_user.organization_id,
        document_category=document_category,
        invoice_id=invoice_id,
        purchase_order_id=purchase_order_id,
    )
    return await ingest_uploaded_file(
        file=file,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        document_category=normalized_category,
        invoice_id=invoice_id,
        purchase_order_id=purchase_order_id,
        description=description,
        db=db,
        upload_dir=UPLOAD_DIR,
    )


@router.post("/upload-batch", response_model=BatchUploadResponse)
async def upload_documents_batch(
    invoice_id: int | None = Form(None),
    purchase_order_id: int | None = Form(None),
    document_category: str = Form(...),
    description: str = Form(None),
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    normalized_category = _validate_document_associations(
        db=db,
        organization_id=current_user.organization_id,
        document_category=document_category,
        invoice_id=invoice_id,
        purchase_order_id=purchase_order_id,
    )
    uploaded: list[dict] = []
    errors: list[dict] = []
    for file in files:
        try:
            doc = await ingest_uploaded_file(
                file=file,
                organization_id=current_user.organization_id,
                actor_email=current_user.email,
                document_category=normalized_category,
                invoice_id=invoice_id,
                purchase_order_id=purchase_order_id,
                description=description,
                db=db,
                upload_dir=UPLOAD_DIR,
            )
            uploaded.append(
                {
                    "id": doc.id,
                    "document_name": doc.document_name,
                    "document_type": doc.document_type,
                    "document_category": doc.document_category,
                }
            )
        except HTTPException as exc:
            errors.append(
                {
                    "filename": file.filename,
                    "status_code": exc.status_code,
                    "detail": exc.detail,
                }
            )
    return BatchUploadResponse(uploaded=uploaded, errors=errors)


@router.get("/", response_model=list[DocumentResponse])
def get_documents(
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    return (
        db.query(Evidence)
        .filter(Evidence.organization_id == current_user.organization_id)
        .all()
    )


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    document = (
        db.query(Evidence)
        .filter(
            Evidence.id == document_id,
            Evidence.organization_id == current_user.organization_id,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.get("/{document_id}/status", response_model=DocumentIngestionStatusResponse)
def get_document_status(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    document = (
        db.query(Evidence)
        .filter(
            Evidence.id == document_id,
            Evidence.organization_id == current_user.organization_id,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    meta = None
    latest_run = None
    if has_table(db, "document_metadata"):
        meta = (
            db.query(DocumentMetadata)
            .filter(
                DocumentMetadata.document_id == document.id,
                DocumentMetadata.organization_id == current_user.organization_id,
            )
            .first()
        )
    if has_table(db, "document_processing_runs"):
        latest_run = (
            db.query(DocumentProcessingRun)
            .filter(
                DocumentProcessingRun.document_id == document.id,
                DocumentProcessingRun.organization_id == current_user.organization_id,
            )
            .order_by(DocumentProcessingRun.id.desc())
            .first()
        )
    return DocumentIngestionStatusResponse(
        evidence_id=document.id,
        document_name=document.document_name,
        document_type=document.document_type,
        document_category=document.document_category,
        mime_type=meta.mime_type if meta else None,
        file_size=meta.file_size if meta else None,
        sha256_checksum=meta.sha256_checksum if meta else None,
        upload_status="stored" if meta else "uploaded",
        processing_status=(
            meta.lifecycle_status
            if meta
            else (latest_run.status if latest_run else ("processed" if document.extracted_text else "uploaded"))
        ),
        page_count=meta.page_count if meta else None,
        retry_count=max(0, (latest_run.attempt - 1)) if latest_run and latest_run.attempt else 0,
        error_message=latest_run.error_message if latest_run else None,
        created_at=meta.created_at if meta else document.uploaded_at,
        updated_at=latest_run.finished_at if latest_run else document.uploaded_at,
    )


@router.get("/{document_id}/pages", response_model=list[DocumentPageResponse])
def get_document_pages(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    document = (
        db.query(Evidence)
        .filter(
            Evidence.id == document_id,
            Evidence.organization_id == current_user.organization_id,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    if not has_table(db, "extracted_sections"):
        return []
    rows = (
        db.query(ExtractedSection)
        .filter(
            ExtractedSection.document_id == document_id,
            ExtractedSection.organization_id == current_user.organization_id,
        )
        .order_by(ExtractedSection.page_number.asc())
        .all()
    )
    return [
        DocumentPageResponse(
            page_number=row.page_number or 1,
            extracted_text=row.extracted_text,
            extraction_method=row.extraction_method,
            confidence=float(row.confidence) if row.confidence is not None else None,
            status="failed" if row.extraction_method.endswith("_failed") else "extracted",
            error_message=row.source_reference if row.extraction_method.endswith("_failed") else None,
            processed_at=row.processing_timestamp,
        )
        for row in rows
    ]


@router.get("/{document_id}/download")
def download_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    document = (
        db.query(Evidence)
        .filter(
            Evidence.id == document_id,
            Evidence.organization_id == current_user.organization_id,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    file_path = _safe_document_path(document, upload_dir=UPLOAD_DIR)
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Document file not found on server")

    return FileResponse(
        path=file_path,
        filename=document.document_name,
        media_type="application/octet-stream",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get("/{document_id}/preview")
def preview_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    document = (
        db.query(Evidence)
        .filter(
            Evidence.id == document_id,
            Evidence.organization_id == current_user.organization_id,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    file_path = _safe_document_path(document, upload_dir=UPLOAD_DIR)
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Document file not found on server")

    extension = file_path.suffix.lower()
    content_types = {
        ".pdf": "application/pdf",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".txt": "text/plain",
    }
    media_type = content_types.get(extension)
    if not media_type:
        raise HTTPException(status_code=415, detail="Preview is not supported for this file type")

    return FileResponse(
        path=file_path,
        filename=document.document_name,
        media_type=media_type,
        content_disposition_type="inline",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "X-Frame-Options": "SAMEORIGIN",
        },
    )


@router.post("/{document_id}/extract")
def extract_document_text(
    document_id: int,
    background_tasks: BackgroundTasks,
    background: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    if background:
        document = (
            db.query(Evidence)
            .filter(
                Evidence.id == document_id,
                Evidence.organization_id == current_user.organization_id,
            )
            .first()
        )
        if not document:
            raise HTTPException(status_code=404, detail="Document not found")
        if has_table(db, "document_metadata"):
            meta = (
                db.query(DocumentMetadata)
                .filter(
                    DocumentMetadata.document_id == document.id,
                    DocumentMetadata.organization_id == current_user.organization_id,
                )
                .first()
            )
            if meta:
                meta.lifecycle_status = "queued"
        if has_table(db, "document_processing_runs"):
            db.add(
                DocumentProcessingRun(
                    organization_id=current_user.organization_id,
                    document_id=document_id,
                    status="queued",
                    attempt=0,
                )
            )
        db.commit()
        bind = db.get_bind()
        background_tasks.add_task(
            run_background_document_extraction,
            document_id=document_id,
            organization_id=current_user.organization_id,
            actor_email=current_user.email,
            is_retry=False,
            upload_dir=UPLOAD_DIR,
            bind=bind,
        )
        return {"status": "queued", "document_id": document_id, "processing_status": "queued"}

    return process_document_extraction(
        db=db,
        document_id=document_id,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        is_retry=False,
        upload_dir=UPLOAD_DIR,
    )


@router.post("/{document_id}/retry")
def retry_document_processing(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    return process_document_extraction(
        db=db,
        document_id=document_id,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        is_retry=True,
        upload_dir=UPLOAD_DIR,
    )


@router.patch("/{document_id}/archive")
def archive_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    document = (
        db.query(Evidence)
        .filter(
            Evidence.id == document_id,
            Evidence.organization_id == current_user.organization_id,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    if has_table(db, "document_metadata"):
        meta = (
            db.query(DocumentMetadata)
            .filter(
                DocumentMetadata.document_id == document.id,
                DocumentMetadata.organization_id == current_user.organization_id,
            )
            .first()
        )
        if meta:
            meta.lifecycle_status = "archived"
    create_audit_log(
        db=db,
        action="ARCHIVE",
        entity_type="Evidence",
        entity_id=document.id,
        actor=current_user.email,
        details=f"Archived document {document.document_name}",
        organization_id=current_user.organization_id,
    )
    db.commit()
    return {
        "message": "Document archived",
        "document_id": document_id,
        "processing_status": "archived",
    }


@router.delete("/{document_id}")
def delete_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: UserResponse = Depends(get_current_user),
):
    return delete_document_and_artifacts(
        db=db,
        document_id=document_id,
        organization_id=current_user.organization_id,
        actor_email=current_user.email,
        upload_dir=UPLOAD_DIR,
    )
