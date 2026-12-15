import hashlib
import logging
import socket
import struct
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from fastapi import HTTPException, UploadFile
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from backend.app.core.config import (
    ALLOWED_EXTENSIONS,
    MAX_ARCHIVE_FILES,
    MAX_ARCHIVE_RATIO,
    MAX_EXTRACTED_ARCHIVE_SIZE,
    MAX_FILE_SIZE,
    MAX_IMAGE_PIXELS,
    UPLOAD_DIR,
    get_clamav_host,
    get_clamav_port,
    get_malware_scanner,
)
from backend.app.models.evidence import Evidence
from backend.app.models.evidence_relationship import EvidenceRelationship
from backend.app.models.phase5 import (
    AISummary,
    AnomalyFinding,
    DocumentChunk,
    DocumentMetadata,
    DocumentProcessingRun,
    ExtractedSection,
    StructuredExtraction,
)
from backend.app.services.audit_service import create_audit_log

logger = logging.getLogger(__name__)

ALLOWED_CATEGORIES = {
    "invoice",
    "purchase_order",
    "delivery_challan",
    "bank_statement",
    "payment_proof",
    "email",
    "credit_note",
    "agreement",
    "other",
}

ALLOWED_MIME_BY_EXTENSION = {
    ".pdf": {"application/pdf", "application/x-pdf"},
    ".png": {"image/png"},
    ".jpg": {"image/jpeg", "image/jpg"},
    ".jpeg": {"image/jpeg", "image/jpg"},
    ".tif": {"image/tiff", "image/x-tiff"},
    ".tiff": {"image/tiff", "image/x-tiff"},
    ".xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/octet-stream",
    },
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/octet-stream",
    },
    ".csv": {"text/csv", "application/csv", "text/plain", "application/vnd.ms-excel"},
    ".txt": {"text/plain"},
}


def has_table(db: Session, table_name: str) -> bool:
    conn = db.connection()
    return inspect(conn).has_table(table_name)


def safe_document_path(document: Evidence, upload_dir: Path | None = None) -> Path:
    """Allow file reads only inside the configured upload root."""
    try:
        path = Path(document.file_path).resolve()
        root = (upload_dir or UPLOAD_DIR).resolve()
        path.relative_to(root)
    except (OSError, ValueError, TypeError) as error:
        raise HTTPException(status_code=404, detail="Document file not found") from error
    return path


def signature_matches(extension: str, chunk: bytes) -> bool:
    """Reject renamed binary files or invalid text files before persisting."""
    if extension in {".csv", ".txt"}:
        if b"\x00" in chunk:
            return False
        try:
            chunk.decode("utf-8-sig")
            return True
        except UnicodeDecodeError:
            return False
    signatures = {
        ".pdf": chunk.startswith(b"%PDF-"),
        ".png": chunk.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpg": chunk.startswith(b"\xff\xd8\xff"),
        ".jpeg": chunk.startswith(b"\xff\xd8\xff"),
        ".tif": chunk.startswith((b"II*\x00", b"MM\x00*")),
        ".tiff": chunk.startswith((b"II*\x00", b"MM\x00*")),
        ".xlsx": chunk.startswith(b"PK\x03\x04"),
        ".docx": chunk.startswith(b"PK\x03\x04"),
    }
    return signatures.get(extension, False)


def validate_decompression_safety(extension: str, file_path: Path, raw_size: int) -> None:
    """Reject archive or pixel decompression bombs and verify archive structure."""
    if extension in {".xlsx", ".docx"}:
        try:
            with zipfile.ZipFile(file_path, "r") as archive:
                infos = archive.infolist()
                if len(infos) > MAX_ARCHIVE_FILES:
                    raise HTTPException(
                        status_code=400,
                        detail="Uploaded archive exceeds allowed entry count",
                    )
                total_uncompressed = sum(info.file_size for info in infos)
                if total_uncompressed > MAX_EXTRACTED_ARCHIVE_SIZE:
                    raise HTTPException(
                        status_code=400,
                        detail="Uploaded archive exceeds safe uncompressed size limit",
                    )
                if raw_size > 0 and (total_uncompressed / raw_size) > MAX_ARCHIVE_RATIO:
                    raise HTTPException(
                        status_code=400,
                        detail="Uploaded archive exceeds safe compression ratio",
                    )
                names = set(archive.namelist())
                if extension == ".docx" and "word/document.xml" not in names:
                    raise HTTPException(
                        status_code=400,
                        detail="Uploaded file is not a valid DOCX document",
                    )
                if extension == ".xlsx" and not any(name.startswith("xl/") for name in names):
                    raise HTTPException(
                        status_code=400,
                        detail="Uploaded file is not a valid XLSX spreadsheet",
                    )
        except HTTPException:
            raise
        except zipfile.BadZipFile as error:
            raise HTTPException(
                status_code=400,
                detail="Uploaded archive is corrupted or invalid",
            ) from error

    if extension in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
        try:
            from PIL import Image
        except ImportError:
            return
        previous_limit = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        try:
            with Image.open(file_path) as image:
                width, height = image.size
                if width * height > MAX_IMAGE_PIXELS:
                    raise HTTPException(
                        status_code=400,
                        detail="Uploaded image exceeds safe pixel dimensions",
                    )
                image.verify()
        except HTTPException:
            raise
        except Exception as error:
            raise HTTPException(
                status_code=400,
                detail="Uploaded image failed safety validation or is corrupted",
            ) from error
        finally:
            Image.MAX_IMAGE_PIXELS = previous_limit


def scan_for_malware(file_path: Path) -> None:
    """Optional malware scanning hook (disabled in dev; ClamAV clamd in production)."""
    scanner = get_malware_scanner()
    if scanner in {"", "disabled", "none"}:
        return
    if scanner != "clamav":
        raise HTTPException(status_code=503, detail="Configured malware scanner is unavailable")
    host = get_clamav_host()
    port = get_clamav_port()
    try:
        with socket.create_connection((host, port), timeout=5.0) as sock:
            sock.sendall(b"zINSTREAM\x00")
            with file_path.open("rb") as fh:
                while True:
                    chunk = fh.read(65536)
                    if not chunk:
                        break
                    sock.sendall(struct.pack("!I", len(chunk)) + chunk)
            sock.sendall(struct.pack("!I", 0))
            response = sock.recv(4096).decode("utf-8", errors="replace").strip()
    except OSError as error:
        logger.error("ClamAV malware scan connection failed: %s", error)
        raise HTTPException(status_code=503, detail="Malware scanning service is unavailable") from error
    if "FOUND" in response:
        raise HTTPException(status_code=400, detail="Uploaded file was rejected by security scanning")
    if not response.endswith("OK\x00") and not response.endswith("OK"):
        logger.error("Unexpected ClamAV scanner response: %s", response)
        raise HTTPException(status_code=503, detail="Malware scanning service returned an invalid response")


async def ingest_uploaded_file(
    *,
    file: UploadFile,
    organization_id: int,
    actor_email: str,
    document_category: str,
    invoice_id: int | None,
    purchase_order_id: int | None,
    description: str | None,
    db: Session,
    upload_dir: Path | None = None,
) -> Evidence:
    original_filename = PurePosixPath((file.filename or "").replace("\\", "/")).name
    if not original_filename:
        raise HTTPException(status_code=400, detail="Filename is required")

    file_extension = Path(original_filename).suffix.lower()
    if file_extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported file type")

    declared_mime = (file.content_type or "").split(";")[0].strip().lower()
    allowed_mimes = ALLOWED_MIME_BY_EXTENSION.get(file_extension, set())
    if declared_mime and allowed_mimes and declared_mime not in allowed_mimes:
        raise HTTPException(status_code=400, detail="Uploaded file MIME type does not match its extension")

    unique_filename = f"{uuid.uuid4().hex}{file_extension}"
    tenant_dir = (upload_dir or UPLOAD_DIR) / f"org_{organization_id}"
    tenant_dir.mkdir(parents=True, exist_ok=True)
    file_path = tenant_dir / unique_filename

    file_size = 0
    digest = hashlib.sha256()

    try:
        with file_path.open("wb") as out_file:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                file_size += len(chunk)
                if file_size > MAX_FILE_SIZE:
                    raise HTTPException(status_code=413, detail="File size exceeds 10 MB limit")
                if file_size == len(chunk) and not signature_matches(file_extension, chunk):
                    raise HTTPException(
                        status_code=400,
                        detail="Uploaded file content does not match its extension",
                    )
                digest.update(chunk)
                out_file.write(chunk)

        if file_size == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")

        validate_decompression_safety(file_extension, file_path, file_size)
        scan_for_malware(file_path)

        checksum = digest.hexdigest()
        has_meta = has_table(db, "document_metadata")
        has_runs = has_table(db, "document_processing_runs")
        if has_meta:
            existing = (
                db.query(DocumentMetadata)
                .filter(
                    DocumentMetadata.organization_id == organization_id,
                    DocumentMetadata.sha256_checksum == checksum,
                )
                .first()
            )
            if existing is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"Duplicate document already uploaded (document_id={existing.document_id})",
                )

        document = Evidence(
            invoice_id=invoice_id,
            purchase_order_id=purchase_order_id,
            organization_id=organization_id,
            document_name=original_filename,
            document_type=file_extension.lstrip(".").upper(),
            document_category=document_category,
            file_path=str(file_path),
            description=description,
        )
        db.add(document)
        db.flush()

        if has_meta:
            db.add(
                DocumentMetadata(
                    organization_id=organization_id,
                    document_id=document.id,
                    uploaded_by=actor_email,
                    original_filename=original_filename,
                    mime_type=declared_mime or "application/octet-stream",
                    file_size=file_size,
                    sha256_checksum=checksum,
                    lifecycle_status="stored",
                )
            )
        if has_runs:
            db.add(
                DocumentProcessingRun(
                    organization_id=organization_id,
                    document_id=document.id,
                    status="uploaded",
                    attempt=0,
                )
            )

        create_audit_log(
            db=db,
            action="CREATE",
            entity_type="Evidence",
            entity_id=document.id,
            new_values={
                "invoice_id": invoice_id,
                "purchase_order_id": purchase_order_id,
                "document_name": original_filename,
                "document_type": document.document_type,
                "document_category": document_category,
                "sha256_checksum": checksum,
                "file_size": file_size,
            },
            actor=actor_email,
            details="Document uploaded and validated successfully",
            organization_id=organization_id,
        )

        db.commit()
        db.refresh(document)
        return document

    except Exception:
        db.rollback()
        if file_path.exists():
            file_path.unlink()
        raise
    finally:
        await file.close()


def delete_document_and_artifacts(
    *,
    db: Session,
    document_id: int,
    organization_id: int,
    actor_email: str,
    upload_dir: Path | None = None,
) -> dict:
    document = (
        db.query(Evidence)
        .filter(Evidence.id == document_id, Evidence.organization_id == organization_id)
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    try:
        from backend.app.rag.vector_store_service import delete_document_vectors

        delete_document_vectors(organization_id, document_id)
    except Exception:
        logger.warning(
            "Vector cleanup failed or skipped for document_id=%s org_id=%s",
            document_id,
            organization_id,
        )

    try:
        file_path = safe_document_path(document, upload_dir=upload_dir)
    except HTTPException:
        file_path = None

    try:
        if has_table(db, "document_chunks"):
            db.query(DocumentChunk).filter(
                DocumentChunk.organization_id == organization_id,
                DocumentChunk.document_id == document_id,
            ).delete(synchronize_session=False)
        if has_table(db, "structured_extractions"):
            db.query(StructuredExtraction).filter(
                StructuredExtraction.organization_id == organization_id,
                StructuredExtraction.document_id == document_id,
            ).delete(synchronize_session=False)
        if has_table(db, "extracted_sections"):
            db.query(ExtractedSection).filter(
                ExtractedSection.organization_id == organization_id,
                ExtractedSection.document_id == document_id,
            ).delete(synchronize_session=False)
        if has_table(db, "document_processing_runs"):
            db.query(DocumentProcessingRun).filter(
                DocumentProcessingRun.organization_id == organization_id,
                DocumentProcessingRun.document_id == document_id,
            ).delete(synchronize_session=False)
        if has_table(db, "document_metadata"):
            db.query(DocumentMetadata).filter(
                DocumentMetadata.organization_id == organization_id,
                DocumentMetadata.document_id == document_id,
            ).delete(synchronize_session=False)
        if has_table(db, "ai_summaries"):
            db.query(AISummary).filter(
                AISummary.organization_id == organization_id,
                AISummary.document_id == document_id,
            ).delete(synchronize_session=False)

        db.query(EvidenceRelationship).filter(
            EvidenceRelationship.organization_id == organization_id,
            (
                (EvidenceRelationship.source_evidence_id == document_id)
                | (EvidenceRelationship.target_evidence_id == document_id)
            ),
        ).delete(synchronize_session=False)

        create_audit_log(
            db=db,
            action="DELETE",
            entity_type="Evidence",
            entity_id=document.id,
            old_values={
                "document_name": document.document_name,
                "document_category": document.document_category,
            },
            actor=actor_email,
            details=f"Deleted document {document.document_name} and associated artifacts",
            organization_id=organization_id,
        )

        db.delete(document)
        db.commit()
    except Exception:
        db.rollback()
        raise

    if file_path is not None and file_path.is_file():
        try:
            file_path.unlink()
        except OSError:
            logger.warning("Could not unlink file for deleted document_id=%s", document_id)

    return {"message": "Document deleted successfully", "document_id": document_id}
