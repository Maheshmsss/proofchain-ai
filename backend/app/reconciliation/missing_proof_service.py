
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.models.purchase_order import PurchaseOrder
from backend.app.models.invoice import Invoice
from backend.app.models.evidence import Evidence

from backend.app.reconciliation.missing_proof_detector import (
    detect_missing_evidence
)

from backend.app.reconciliation.evidence_requirements import (
    REQUIRED_EVIDENCE,
    CONDITIONAL_EVIDENCE,
    OPTIONAL_EVIDENCE
)


def detect_missing_proof_for_purchase_order(
    db: Session,
    purchase_order_id: int,
    organization_id: int,
) -> dict:

    # Step 1: Find the Purchase Order
    purchase_order = (
        db.query(PurchaseOrder)
        .filter(PurchaseOrder.id == purchase_order_id,
                PurchaseOrder.organization_id == organization_id)
        .first()
    )

    if not purchase_order:
        return {
            "status": "purchase_order_not_found",
            "message": "Purchase Order was not found."
        }

    # Step 2: Find invoices linked to this Purchase Order
    invoices = (
        db.query(Invoice)
        .filter(
            Invoice.purchase_order_id == purchase_order_id
            ,Invoice.organization_id == organization_id
        )
        .all()
    )

    invoice_ids = [invoice.id for invoice in invoices]

    # Step 3: Find evidence linked to the PO or its invoices
    if invoice_ids:
        evidence_records = (
            db.query(Evidence)
            .filter(
                or_(
                    Evidence.purchase_order_id == purchase_order_id,
                    Evidence.invoice_id.in_(invoice_ids)
                ),
                Evidence.organization_id == organization_id
            )
            .order_by(Evidence.uploaded_at.desc())
            .all()
        )
    else:
        evidence_records = (
            db.query(Evidence)
            .filter(
                Evidence.purchase_order_id == purchase_order_id
                ,Evidence.organization_id == organization_id
            )
            .order_by(Evidence.uploaded_at.desc())
            .all()
        )

    # Step 4: Ignore unrelated document categories
    relevant_categories = (
        REQUIRED_EVIDENCE
        + CONDITIONAL_EVIDENCE
        + OPTIONAL_EVIDENCE
    )

    relevant_records = [
        evidence
        for evidence in evidence_records
        if evidence.document_category in relevant_categories
    ]

    # Collect categories of relevant uploaded documents
    available_evidence = list({
        evidence.document_category
        for evidence in relevant_records
    })

    # Step 5: Detect missing required evidence
    missing_proof_result = detect_missing_evidence(
        available_evidence
    )

    # Step 6: Prepare details of all relevant documents
    documents = []

    for evidence in relevant_records:
        documents.append({
            "evidence_id": evidence.id,
            "document_name": evidence.document_name,
            "document_category": evidence.document_category,
            "invoice_id": evidence.invoice_id,
            "purchase_order_id": evidence.purchase_order_id,
            "extracted_data_available": bool(
                evidence.extracted_data
            )
        })

    # Step 7: Find uploaded documents without extracted data
    unprocessed_evidence = [
        {
            "evidence_id": evidence.id,
            "document_name": evidence.document_name,
            "document_category": evidence.document_category
        }
        for evidence in relevant_records
        if not evidence.extracted_data
    ]

    # Step 8: Return the complete result
    return {
        "status": "success",
        "purchase_order_id": purchase_order.id,
        "po_number": purchase_order.po_number,
        "linked_invoice_ids": invoice_ids,
        "available_evidence": available_evidence,
        "documents": documents,
        "unprocessed_evidence": unprocessed_evidence,
        "missing_proof_analysis": missing_proof_result
    }
