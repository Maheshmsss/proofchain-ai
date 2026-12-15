"""Shared read-only, tenant-isolated repository & summary helpers.

Reused by both FastAPI endpoints and Phase 6 MCP tools so business filtering,
pagination, serialization, and organization isolation live in one place.
"""

from datetime import date, datetime
from decimal import Decimal
import json
from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from backend.app.models.customer import Customer
from backend.app.models.delivery import Delivery
from backend.app.models.evidence import Evidence
from backend.app.models.evidence_relationship import EvidenceRelationship
from backend.app.models.invoice import Invoice
from backend.app.models.payment import Payment
from backend.app.models.phase5 import (
    DocumentMetadata,
    DocumentProcessingRun,
    ExtractedSection,
    StructuredExtraction,
)
from backend.app.models.purchase_order import PurchaseOrder
from backend.app.reconciliation.evidence_graph_service import get_evidence_connections
from backend.app.services.document_ingestion_service import has_table


def _num(value: Decimal | float | int | None) -> float | None:
    return float(value) if value is not None else None


def _iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _clamp_pagination(limit: int = 50, offset: int = 0) -> tuple[int, int]:
    return max(1, min(100, int(limit))), max(0, int(offset))


def _serialize_customer(row: Customer) -> dict[str, Any]:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "company_name": row.company_name,
        "email": row.email,
        "phone": row.phone,
        "address": row.address,
    }


def _serialize_invoice(row: Invoice, paid_amount: Decimal | None = None) -> dict[str, Any]:
    paid = paid_amount if paid_amount is not None else Decimal("0")
    outstanding = max(row.total_amount - paid, Decimal("0"))
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "invoice_number": row.invoice_number,
        "customer_id": row.customer_id,
        "purchase_order_id": row.purchase_order_id,
        "invoice_date": _iso(row.invoice_date),
        "due_date": _iso(row.due_date),
        "total_amount": _num(row.total_amount),
        "paid_amount": _num(paid),
        "outstanding_amount": _num(outstanding),
        "status": row.status,
    }


def _serialize_po(row: PurchaseOrder) -> dict[str, Any]:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "po_number": row.po_number,
        "customer_id": row.customer_id,
        "po_date": _iso(row.po_date),
        "total_amount": _num(row.total_amount),
        "total_quantity": _num(row.total_quantity),
        "status": row.status,
    }


def _serialize_payment(row: Payment) -> dict[str, Any]:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "invoice_id": row.invoice_id,
        "payment_reference": row.payment_reference,
        "payment_date": _iso(row.payment_date),
        "amount": _num(row.amount),
        "payment_method": row.payment_method,
        "status": row.status,
    }


def _serialize_delivery(row: Delivery) -> dict[str, Any]:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "delivery_number": row.delivery_number,
        "customer_id": row.customer_id,
        "purchase_order_id": row.purchase_order_id,
        "delivery_date": _iso(row.delivery_date),
        "quantity_delivered": row.quantity_delivered,
        "status": row.status,
    }


def _serialize_evidence_safe(row: Evidence) -> dict[str, Any]:
    """Serialize document/evidence metadata without exposing internal filesystem paths."""
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "invoice_id": row.invoice_id,
        "purchase_order_id": row.purchase_order_id,
        "document_name": row.document_name,
        "document_type": row.document_type,
        "document_category": row.document_category,
        "description": row.description,
        "has_extracted_text": bool((row.extracted_text or "").strip()),
        "preview_url": f"/documents/{row.id}/preview",
        "download_url": f"/documents/{row.id}/download",
        "uploaded_at": _iso(row.uploaded_at),
    }


def list_customers_for_org(
    db: Session,
    organization_id: int,
    *,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    lim, off = _clamp_pagination(limit, offset)
    query = db.query(Customer).filter(Customer.organization_id == organization_id)
    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(or_(Customer.company_name.ilike(term), Customer.email.ilike(term)))
    total = query.count()
    rows = query.order_by(Customer.id.asc()).offset(off).limit(lim).all()
    return {
        "organization_id": organization_id,
        "total": total,
        "limit": lim,
        "offset": off,
        "items": [_serialize_customer(r) for r in rows],
    }


def get_customer_details_for_org(
    db: Session,
    organization_id: int,
    customer_id: int,
) -> dict[str, Any] | None:
    customer = (
        db.query(Customer)
        .filter(Customer.id == customer_id, Customer.organization_id == organization_id)
        .first()
    )
    if not customer:
        return None
    invoices = (
        db.query(Invoice)
        .filter(Invoice.customer_id == customer_id, Invoice.organization_id == organization_id)
        .order_by(Invoice.id.asc())
        .all()
    )
    pos = (
        db.query(PurchaseOrder)
        .filter(
            PurchaseOrder.customer_id == customer_id,
            PurchaseOrder.organization_id == organization_id,
        )
        .order_by(PurchaseOrder.id.asc())
        .all()
    )
    return {
        **_serialize_customer(customer),
        "invoice_count": len(invoices),
        "purchase_order_count": len(pos),
        "invoices": [_serialize_invoice(inv) for inv in invoices[:25]],
        "purchase_orders": [_serialize_po(po) for po in pos[:25]],
    }


def list_invoices_for_org(
    db: Session,
    organization_id: int,
    *,
    status: str | None = None,
    customer_id: int | None = None,
    invoice_number: str | None = None,
    unpaid_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    lim, off = _clamp_pagination(limit, offset)
    query = db.query(Invoice).filter(Invoice.organization_id == organization_id)
    if status and status.strip():
        query = query.filter(Invoice.status == status.strip())
    if customer_id is not None:
        query = query.filter(Invoice.customer_id == customer_id)
    if invoice_number and invoice_number.strip():
        query = query.filter(Invoice.invoice_number.ilike(f"%{invoice_number.strip()}%"))
    if unpaid_only:
        query = query.filter(Invoice.status.in_(["Pending", "Partially Paid", "Unpaid"]))

    paid_by_invoice = dict(
        db.query(Payment.invoice_id, func.sum(Payment.amount))
        .filter(Payment.organization_id == organization_id)
        .group_by(Payment.invoice_id)
        .all()
    )
    total = query.count()
    rows = query.order_by(Invoice.id.asc()).offset(off).limit(lim).all()
    return {
        "organization_id": organization_id,
        "total": total,
        "limit": lim,
        "offset": off,
        "items": [_serialize_invoice(r, paid_by_invoice.get(r.id)) for r in rows],
    }


def get_invoice_details_for_org(
    db: Session,
    organization_id: int,
    *,
    invoice_id: int | None = None,
    invoice_number: str | None = None,
) -> dict[str, Any] | None:
    query = db.query(Invoice).filter(Invoice.organization_id == organization_id)
    if invoice_id is not None:
        query = query.filter(Invoice.id == invoice_id)
    elif invoice_number and invoice_number.strip():
        query = query.filter(Invoice.invoice_number == invoice_number.strip())
    else:
        return None
    invoice = query.first()
    if not invoice:
        return None

    customer = (
        db.query(Customer)
        .filter(Customer.id == invoice.customer_id, Customer.organization_id == organization_id)
        .first()
    )
    po = None
    if invoice.purchase_order_id is not None:
        po = (
            db.query(PurchaseOrder)
            .filter(
                PurchaseOrder.id == invoice.purchase_order_id,
                PurchaseOrder.organization_id == organization_id,
            )
            .first()
        )
    payments = (
        db.query(Payment)
        .filter(Payment.invoice_id == invoice.id, Payment.organization_id == organization_id)
        .order_by(Payment.id.asc())
        .all()
    )
    evidence_rows = (
        db.query(Evidence)
        .filter(Evidence.invoice_id == invoice.id, Evidence.organization_id == organization_id)
        .order_by(Evidence.id.asc())
        .all()
    )
    paid = sum((p.amount for p in payments), Decimal("0"))
    return {
        **_serialize_invoice(invoice, paid),
        "customer": _serialize_customer(customer) if customer else None,
        "purchase_order": _serialize_po(po) if po else None,
        "payments": [_serialize_payment(p) for p in payments],
        "evidence": [_serialize_evidence_safe(e) for e in evidence_rows],
    }


def list_purchase_orders_for_org(
    db: Session,
    organization_id: int,
    *,
    status: str | None = None,
    customer_id: int | None = None,
    po_number: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    lim, off = _clamp_pagination(limit, offset)
    query = db.query(PurchaseOrder).filter(PurchaseOrder.organization_id == organization_id)
    if status and status.strip():
        query = query.filter(PurchaseOrder.status == status.strip())
    if customer_id is not None:
        query = query.filter(PurchaseOrder.customer_id == customer_id)
    if po_number and po_number.strip():
        query = query.filter(PurchaseOrder.po_number.ilike(f"%{po_number.strip()}%"))
    total = query.count()
    rows = query.order_by(PurchaseOrder.id.asc()).offset(off).limit(lim).all()
    return {
        "organization_id": organization_id,
        "total": total,
        "limit": lim,
        "offset": off,
        "items": [_serialize_po(r) for r in rows],
    }


def get_purchase_order_details_for_org(
    db: Session,
    organization_id: int,
    *,
    purchase_order_id: int | None = None,
    po_number: str | None = None,
) -> dict[str, Any] | None:
    query = db.query(PurchaseOrder).filter(PurchaseOrder.organization_id == organization_id)
    if purchase_order_id is not None:
        query = query.filter(PurchaseOrder.id == purchase_order_id)
    elif po_number and po_number.strip():
        query = query.filter(PurchaseOrder.po_number == po_number.strip())
    else:
        return None
    po = query.first()
    if not po:
        return None
    invoices = (
        db.query(Invoice)
        .filter(Invoice.purchase_order_id == po.id, Invoice.organization_id == organization_id)
        .all()
    )
    deliveries = (
        db.query(Delivery)
        .filter(Delivery.purchase_order_id == po.id, Delivery.organization_id == organization_id)
        .all()
    )
    evidence_rows = (
        db.query(Evidence)
        .filter(Evidence.purchase_order_id == po.id, Evidence.organization_id == organization_id)
        .all()
    )
    return {
        **_serialize_po(po),
        "invoices": [_serialize_invoice(i) for i in invoices],
        "deliveries": [_serialize_delivery(d) for d in deliveries],
        "evidence": [_serialize_evidence_safe(e) for e in evidence_rows],
    }


def list_payments_for_org(
    db: Session,
    organization_id: int,
    *,
    invoice_id: int | None = None,
    payment_reference: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    lim, off = _clamp_pagination(limit, offset)
    query = db.query(Payment).filter(Payment.organization_id == organization_id)
    if invoice_id is not None:
        query = query.filter(Payment.invoice_id == invoice_id)
    if payment_reference and payment_reference.strip():
        query = query.filter(Payment.payment_reference.ilike(f"%{payment_reference.strip()}%"))
    total = query.count()
    rows = query.order_by(Payment.id.asc()).offset(off).limit(lim).all()
    return {
        "organization_id": organization_id,
        "total": total,
        "limit": lim,
        "offset": off,
        "items": [_serialize_payment(r) for r in rows],
    }


def get_payment_details_for_org(
    db: Session,
    organization_id: int,
    payment_id: int,
) -> dict[str, Any] | None:
    payment = (
        db.query(Payment)
        .filter(Payment.id == payment_id, Payment.organization_id == organization_id)
        .first()
    )
    if not payment:
        return None
    invoice = (
        db.query(Invoice)
        .filter(Invoice.id == payment.invoice_id, Invoice.organization_id == organization_id)
        .first()
    )
    return {
        **_serialize_payment(payment),
        "invoice": _serialize_invoice(invoice) if invoice else None,
    }


def list_deliveries_for_org(
    db: Session,
    organization_id: int,
    *,
    purchase_order_id: int | None = None,
    customer_id: int | None = None,
    delivery_number: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    lim, off = _clamp_pagination(limit, offset)
    query = db.query(Delivery).filter(Delivery.organization_id == organization_id)
    if purchase_order_id is not None:
        query = query.filter(Delivery.purchase_order_id == purchase_order_id)
    if customer_id is not None:
        query = query.filter(Delivery.customer_id == customer_id)
    if delivery_number and delivery_number.strip():
        query = query.filter(Delivery.delivery_number.ilike(f"%{delivery_number.strip()}%"))
    total = query.count()
    rows = query.order_by(Delivery.id.asc()).offset(off).limit(lim).all()
    return {
        "organization_id": organization_id,
        "total": total,
        "limit": lim,
        "offset": off,
        "items": [_serialize_delivery(r) for r in rows],
    }


def get_delivery_details_for_org(
    db: Session,
    organization_id: int,
    delivery_id: int,
) -> dict[str, Any] | None:
    delivery = (
        db.query(Delivery)
        .filter(Delivery.id == delivery_id, Delivery.organization_id == organization_id)
        .first()
    )
    if not delivery:
        return None
    po = (
        db.query(PurchaseOrder)
        .filter(
            PurchaseOrder.id == delivery.purchase_order_id,
            PurchaseOrder.organization_id == organization_id,
        )
        .first()
    )
    return {
        **_serialize_delivery(delivery),
        "purchase_order": _serialize_po(po) if po else None,
    }


def get_financial_summary_for_org(db: Session, organization_id: int) -> dict[str, Any]:
    invoices = db.query(Invoice).filter(Invoice.organization_id == organization_id).all()
    paid_by_invoice = dict(
        db.query(Payment.invoice_id, func.sum(Payment.amount))
        .filter(Payment.organization_id == organization_id)
        .group_by(Payment.invoice_id)
        .all()
    )
    total_invoice_amount = sum((inv.total_amount for inv in invoices), Decimal("0"))
    total_payments = sum(
        (amount for amount in paid_by_invoice.values() if amount is not None), Decimal("0")
    )
    outstanding_amount = sum(
        (
            max(inv.total_amount - (paid_by_invoice.get(inv.id) or Decimal("0")), Decimal("0"))
            for inv in invoices
        ),
        Decimal("0"),
    )
    today = date.today()
    overdue_invoices = sum(
        1
        for inv in invoices
        if inv.due_date < today and inv.total_amount > (paid_by_invoice.get(inv.id) or Decimal("0"))
    )
    pending_invoices = sum(1 for inv in invoices if inv.status == "Pending")
    partially_paid_invoices = sum(1 for inv in invoices if inv.status == "Partially Paid")
    return {
        "total_customers": db.query(func.count(Customer.id))
        .filter(Customer.organization_id == organization_id)
        .scalar()
        or 0,
        "total_invoices": len(invoices),
        "total_invoice_amount": float(total_invoice_amount),
        "total_payments_received": float(total_payments),
        "total_outstanding_amount": float(outstanding_amount),
        "overdue_invoices": overdue_invoices,
        "pending_invoices": pending_invoices,
        "partially_paid_invoices": partially_paid_invoices,
    }


def get_evidence_summary_for_org(db: Session, organization_id: int) -> dict[str, Any]:
    docs = db.query(Evidence).filter(Evidence.organization_id == organization_id).all()
    relationships = (
        db.query(EvidenceRelationship)
        .filter(EvidenceRelationship.organization_id == organization_id)
        .all()
    )
    categories: dict[str, int] = {}
    for d in docs:
        cat = d.document_category or "uncategorized"
        categories[cat] = categories.get(cat, 0) + 1

    status_counts: dict[str, int] = {}
    if has_table(db, "document_metadata"):
        metas = (
            db.query(DocumentMetadata)
            .filter(DocumentMetadata.organization_id == organization_id)
            .all()
        )
        for m in metas:
            status_counts[m.lifecycle_status] = status_counts.get(m.lifecycle_status, 0) + 1

    verified_rels = sum(1 for r in relationships if r.verification_status == "verified")
    suggested_rels = sum(1 for r in relationships if r.verification_status in {"suggested", "pending"})
    return {
        "organization_id": organization_id,
        "total_evidence_documents": len(docs),
        "documents_by_category": categories,
        "processing_status_counts": status_counts,
        "total_relationships": len(relationships),
        "verified_relationships": verified_rels,
        "pending_relationships": suggested_rels,
    }


def search_documents_for_org(
    db: Session,
    organization_id: int,
    *,
    query_text: str | None = None,
    document_category: str | None = None,
    invoice_id: int | None = None,
    purchase_order_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    lim, off = _clamp_pagination(limit, offset)
    query = db.query(Evidence).filter(Evidence.organization_id == organization_id)
    if document_category and document_category.strip():
        query = query.filter(Evidence.document_category == document_category.strip().lower())
    if invoice_id is not None:
        query = query.filter(Evidence.invoice_id == invoice_id)
    if purchase_order_id is not None:
        query = query.filter(Evidence.purchase_order_id == purchase_order_id)
    if query_text and query_text.strip():
        term = f"%{query_text.strip()}%"
        query = query.filter(
            or_(
                Evidence.document_name.ilike(term),
                Evidence.description.ilike(term),
                Evidence.extracted_text.ilike(term),
            )
        )
    total = query.count()
    rows = query.order_by(Evidence.id.desc()).offset(off).limit(lim).all()
    return {
        "organization_id": organization_id,
        "total": total,
        "limit": lim,
        "offset": off,
        "items": [_serialize_evidence_safe(r) for r in rows],
    }


def get_document_details_for_org(
    db: Session,
    organization_id: int,
    document_id: int,
) -> dict[str, Any] | None:
    doc = (
        db.query(Evidence)
        .filter(Evidence.id == document_id, Evidence.organization_id == organization_id)
        .first()
    )
    if not doc:
        return None
    meta = None
    if has_table(db, "document_metadata"):
        meta = (
            db.query(DocumentMetadata)
            .filter(
                DocumentMetadata.document_id == doc.id,
                DocumentMetadata.organization_id == organization_id,
            )
            .first()
        )
    return {
        **_serialize_evidence_safe(doc),
        "mime_type": meta.mime_type if meta else None,
        "file_size": meta.file_size if meta else None,
        "sha256_checksum": meta.sha256_checksum if meta else None,
        "lifecycle_status": meta.lifecycle_status if meta else "uploaded",
        "page_count": meta.page_count if meta else None,
    }


def get_document_extraction_for_org(
    db: Session,
    organization_id: int,
    document_id: int,
) -> dict[str, Any] | None:
    doc = (
        db.query(Evidence)
        .filter(Evidence.id == document_id, Evidence.organization_id == organization_id)
        .first()
    )
    if not doc:
        return None
    pages = []
    if has_table(db, "extracted_sections"):
        rows = (
            db.query(ExtractedSection)
            .filter(
                ExtractedSection.document_id == doc.id,
                ExtractedSection.organization_id == organization_id,
            )
            .order_by(ExtractedSection.page_number.asc())
            .all()
        )
        pages = [
            {
                "page_number": r.page_number,
                "extraction_method": r.extraction_method,
                "confidence": float(r.confidence) if r.confidence is not None else None,
                "extracted_text": (r.extracted_text or "")[:8000],
                "processing_timestamp": _iso(r.processing_timestamp),
            }
            for r in rows
        ]
    structured = []
    if has_table(db, "structured_extractions"):
        s_rows = (
            db.query(StructuredExtraction)
            .filter(
                StructuredExtraction.document_id == doc.id,
                StructuredExtraction.organization_id == organization_id,
            )
            .order_by(StructuredExtraction.id.desc())
            .all()
        )
        structured = [
            {
                "id": sr.id,
                "document_type": sr.document_type,
                "review_status": sr.review_status,
                "ai_extracted": json.loads(sr.payload_json).get("ai_extracted", {}),
                "user_confirmed": json.loads(sr.payload_json).get("user_confirmed"),
            }
            for sr in s_rows
        ]
    return {
        "document_id": doc.id,
        "organization_id": organization_id,
        "document_name": doc.document_name,
        "combined_text_preview": (doc.extracted_text or "")[:8000],
        "pages": pages,
        "structured_extractions": structured,
    }


def get_document_processing_status_for_org(
    db: Session,
    organization_id: int,
    document_id: int,
) -> dict[str, Any] | None:
    doc = (
        db.query(Evidence)
        .filter(Evidence.id == document_id, Evidence.organization_id == organization_id)
        .first()
    )
    if not doc:
        return None
    meta = None
    latest_run = None
    if has_table(db, "document_metadata"):
        meta = (
            db.query(DocumentMetadata)
            .filter(
                DocumentMetadata.document_id == doc.id,
                DocumentMetadata.organization_id == organization_id,
            )
            .first()
        )
    if has_table(db, "document_processing_runs"):
        latest_run = (
            db.query(DocumentProcessingRun)
            .filter(
                DocumentProcessingRun.document_id == doc.id,
                DocumentProcessingRun.organization_id == organization_id,
            )
            .order_by(DocumentProcessingRun.id.desc())
            .first()
        )
    return {
        "document_id": doc.id,
        "organization_id": organization_id,
        "document_name": doc.document_name,
        "lifecycle_status": meta.lifecycle_status if meta else ("processed" if doc.extracted_text else "uploaded"),
        "page_count": meta.page_count if meta else None,
        "latest_run_status": latest_run.status if latest_run else None,
        "attempt": latest_run.attempt if latest_run else 0,
        "error_code": latest_run.error_code if latest_run else None,
        "error_message": latest_run.error_message if latest_run else None,
        "finished_at": _iso(latest_run.finished_at) if latest_run else None,
    }


def get_evidence_relationships_for_org(
    db: Session,
    organization_id: int,
    *,
    evidence_id: int | None = None,
    verification_status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    lim, off = _clamp_pagination(limit, offset)
    query = db.query(EvidenceRelationship).filter(
        EvidenceRelationship.organization_id == organization_id
    )
    if evidence_id is not None:
        query = query.filter(
            or_(
                EvidenceRelationship.source_evidence_id == evidence_id,
                EvidenceRelationship.target_evidence_id == evidence_id,
            )
        )
    if verification_status and verification_status.strip():
        query = query.filter(
            EvidenceRelationship.verification_status == verification_status.strip().lower()
        )
    total = query.count()
    rows = query.order_by(EvidenceRelationship.id.desc()).offset(off).limit(lim).all()
    return {
        "organization_id": organization_id,
        "total": total,
        "limit": lim,
        "offset": off,
        "items": [
            {
                "id": r.id,
                "source_evidence_id": r.source_evidence_id,
                "target_evidence_id": r.target_evidence_id,
                "relationship_type": r.relationship_type,
                "verification_status": r.verification_status,
                "confidence_score": float(r.confidence_score) if r.confidence_score is not None else None,
                "explanation": r.explanation,
                "verified_by": r.verified_by,
                "created_at": _iso(r.created_at),
            }
            for r in rows
        ],
    }


def get_evidence_graph_for_org(
    db: Session,
    organization_id: int,
    *,
    evidence_id: int | None = None,
) -> dict[str, Any]:
    if evidence_id is not None:
        return get_evidence_connections(
            db=db, evidence_id=evidence_id, organization_id=organization_id
        )
    docs = (
        db.query(Evidence)
        .filter(Evidence.organization_id == organization_id)
        .order_by(Evidence.id.asc())
        .limit(200)
        .all()
    )
    rels = (
        db.query(EvidenceRelationship)
        .filter(EvidenceRelationship.organization_id == organization_id)
        .order_by(EvidenceRelationship.id.asc())
        .limit(400)
        .all()
    )
    return {
        "organization_id": organization_id,
        "nodes": [_serialize_evidence_safe(d) for d in docs],
        "edges": [
            {
                "id": r.id,
                "source_evidence_id": r.source_evidence_id,
                "target_evidence_id": r.target_evidence_id,
                "relationship_type": r.relationship_type,
                "verification_status": r.verification_status,
                "confidence_score": float(r.confidence_score) if r.confidence_score is not None else None,
            }
            for r in rels
        ],
    }
