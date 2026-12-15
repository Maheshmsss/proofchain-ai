"""Intelligent evidence relationship matching (deterministic signals + optional LLM reasoning)."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.customer import Customer
from backend.app.models.delivery import Delivery
from backend.app.models.evidence import Evidence
from backend.app.models.evidence_relationship import EvidenceRelationship
from backend.app.models.invoice import Invoice
from backend.app.models.payment import Payment
from backend.app.models.purchase_order import PurchaseOrder
from backend.app.models.phase5 import StructuredExtraction
from backend.app.reconciliation.evidence_graph_service import ALLOWED_RELATIONSHIP_TYPES
from backend.app.services.audit_service import create_audit_log
from backend.app.services.document_ingestion_service import has_table


def _norm(value: Any) -> str:
    return " ".join(str(value or "").strip().casefold().split())


def _dec(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace(",", "").replace("$", "").replace("₹", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _load_structured_for_docs(db: Session, org_id: int) -> dict[int, dict[str, Any]]:
    result: dict[int, dict[str, Any]] = {}
    if has_table(db, "structured_extractions"):
        rows = (
            db.query(StructuredExtraction)
            .filter(StructuredExtraction.organization_id == org_id)
            .order_by(StructuredExtraction.id.asc())
            .all()
        )
        for row in rows:
            try:
                result[row.document_id] = json.loads(row.payload_json)
            except Exception:
                pass
    return result


def _evidence_data(doc: Evidence, structured_map: dict[int, dict[str, Any]]) -> dict[str, Any]:
    data = dict(structured_map.get(doc.id, {}))
    if not data and doc.extracted_data:
        try:
            loaded = json.loads(doc.extracted_data)
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            pass
    return data


def _relationship_already_handled(
    db: Session, org_id: int, first_id: int, second_id: int, rel_type: str
) -> bool:
    return (
        db.query(EvidenceRelationship)
        .filter(
            EvidenceRelationship.organization_id == org_id,
            EvidenceRelationship.relationship_type == rel_type,
            (
                (
                    (EvidenceRelationship.source_evidence_id == first_id)
                    & (EvidenceRelationship.target_evidence_id == second_id)
                )
                | (
                    (EvidenceRelationship.source_evidence_id == second_id)
                    & (EvidenceRelationship.target_evidence_id == first_id)
                )
            ),
        )
        .first()
        is not None
    )


def generate_intelligent_suggestions(db: Session, organization_id: int) -> dict[str, Any]:
    docs = (
        db.query(Evidence)
        .filter(Evidence.organization_id == organization_id)
        .order_by(Evidence.id.asc())
        .all()
    )
    structured_map = _load_structured_for_docs(db, organization_id)
    customers = {
        c.id: c
        for c in db.query(Customer).filter(Customer.organization_id == organization_id).all()
    }
    invoices = db.query(Invoice).filter(Invoice.organization_id == organization_id).all()
    pos = db.query(PurchaseOrder).filter(PurchaseOrder.organization_id == organization_id).all()
    payments = db.query(Payment).filter(Payment.organization_id == organization_id).all()
    deliveries = db.query(Delivery).filter(Delivery.organization_id == organization_id).all()

    document_suggestions: list[dict[str, Any]] = []
    record_suggestions: list[dict[str, Any]] = []

    # 1. Document-to-Document candidate relationships
    for i, src in enumerate(docs):
        src_data = _evidence_data(src, structured_map)
        src_text = (src.extracted_text or "").lower()
        src_cat = (src.document_category or "").lower()

        for dst in docs[i + 1 :]:
            dst_data = _evidence_data(dst, structured_map)
            dst_text = (dst.extracted_text or "").lower()
            dst_cat = (dst.document_category or "").lower()

            pair = {src_cat, dst_cat}
            if pair == {"invoice", "purchase_order"}:
                rel_type = "invoice_matches_purchase_order"
            elif pair == {"delivery_challan", "purchase_order"}:
                rel_type = "delivery_challan_confirms_purchase_order"
            elif pair == {"delivery_challan", "invoice"}:
                rel_type = "delivery_challan_supports_invoice"
            elif pair in ({"payment_proof", "invoice"}, {"bank_statement", "invoice"}):
                rel_type = "payment_settles_invoice"
            else:
                continue

            if _relationship_already_handled(db, organization_id, src.id, dst.id, rel_type):
                continue

            signals: list[str] = []
            score = 0.0

            po_left = _norm(src_data.get("po_number") or src_data.get("purchase_order_number"))
            po_right = _norm(dst_data.get("po_number") or dst_data.get("purchase_order_number"))
            if po_left and po_right and po_left == po_right:
                signals.append(f"PO number match ({po_left})")
                score += 0.45
            elif po_left and po_left in dst_text:
                signals.append(f"PO reference '{po_left}' mentioned in target text")
                score += 0.35

            inv_left = _norm(src_data.get("invoice_number"))
            inv_right = _norm(dst_data.get("invoice_number"))
            if inv_left and inv_right and inv_left == inv_right:
                signals.append(f"Invoice number match ({inv_left})")
                score += 0.45
            elif inv_left and inv_left in dst_text:
                signals.append(f"Invoice reference '{inv_left}' mentioned in target text")
                score += 0.35

            amt_left = _dec(src_data.get("total_amount") or src_data.get("amount"))
            amt_right = _dec(dst_data.get("total_amount") or dst_data.get("amount"))
            if amt_left is not None and amt_right is not None:
                if abs(amt_left - amt_right) <= Decimal("0.01"):
                    signals.append(f"Amount matches ({amt_left})")
                    score += 0.30
                else:
                    signals.append(f"Amount mismatch ({amt_left} vs {amt_right})")
                    score = max(0.1, score - 0.15)

            vendor_left = _norm(src_data.get("vendor_name") or src_data.get("supplier"))
            vendor_right = _norm(dst_data.get("vendor_name") or dst_data.get("supplier"))
            if vendor_left and vendor_right:
                if vendor_left == vendor_right:
                    signals.append(f"Vendor/supplier matches ({vendor_left})")
                    score += 0.25
                else:
                    signals.append(f"Vendor mismatch ({vendor_left} vs {vendor_right})")

            if not signals:
                continue

            bounded_score = round(min(1.0, max(0.0, score)), 2)
            document_suggestions.append(
                {
                    "source_evidence_id": src.id,
                    "source_document": src.document_name,
                    "target_evidence_id": dst.id,
                    "target_document": dst.document_name,
                    "relationship_type": rel_type,
                    "confidence_score": bounded_score,
                    "matching_signals": signals,
                    "status": "SUGGESTED" if bounded_score >= 0.6 else "NEEDS_REVIEW",
                    "explanation": "; ".join(signals),
                }
            )

    # 2. Evidence-to-Business-Record matches (read-only suggestions)
    for doc in docs:
        data = _evidence_data(doc, structured_map)
        doc_text = (doc.extracted_text or "").lower()
        doc_inv = _norm(data.get("invoice_number"))
        doc_po = _norm(data.get("po_number") or data.get("purchase_order_number"))
        doc_amt = _dec(data.get("total_amount") or data.get("amount"))
        doc_vendor = _norm(data.get("vendor_name") or data.get("customer_name") or data.get("supplier"))

        for inv in invoices:
            signals = []
            score = 0.0
            if doc_inv and doc_inv == _norm(inv.invoice_number):
                signals.append(f"Exact invoice number match ({inv.invoice_number})")
                score += 0.55
            elif _norm(inv.invoice_number) and _norm(inv.invoice_number) in doc_text:
                signals.append(f"Invoice number '{inv.invoice_number}' found in text")
                score += 0.40
            if doc_amt is not None and abs(doc_amt - inv.total_amount) <= Decimal("0.01"):
                signals.append(f"Invoice amount matches ({inv.total_amount})")
                score += 0.30
            cust = customers.get(inv.customer_id)
            if cust and doc_vendor and _norm(cust.company_name) == doc_vendor:
                signals.append(f"Customer name matches ({cust.company_name})")
                score += 0.15
            if signals:
                record_suggestions.append(
                    {
                        "evidence_id": doc.id,
                        "document_name": doc.document_name,
                        "record_type": "Invoice",
                        "record_id": inv.id,
                        "record_reference": inv.invoice_number,
                        "confidence_score": round(min(1.0, score), 2),
                        "matching_signals": signals,
                        "status": "SUGGESTED" if score >= 0.6 else "NEEDS_REVIEW",
                    }
                )

        for po in pos:
            signals = []
            score = 0.0
            if doc_po and doc_po == _norm(po.po_number):
                signals.append(f"Exact PO number match ({po.po_number})")
                score += 0.60
            elif _norm(po.po_number) and _norm(po.po_number) in doc_text:
                signals.append(f"PO number '{po.po_number}' found in text")
                score += 0.40
            if doc_amt is not None and abs(doc_amt - po.total_amount) <= Decimal("0.01"):
                signals.append(f"PO amount matches ({po.total_amount})")
                score += 0.30
            if signals:
                record_suggestions.append(
                    {
                        "evidence_id": doc.id,
                        "document_name": doc.document_name,
                        "record_type": "PurchaseOrder",
                        "record_id": po.id,
                        "record_reference": po.po_number,
                        "confidence_score": round(min(1.0, score), 2),
                        "matching_signals": signals,
                        "status": "SUGGESTED" if score >= 0.6 else "NEEDS_REVIEW",
                    }
                )

        doc_pay_ref = _norm(data.get("payment_reference"))
        for pay in payments:
            signals = []
            score = 0.0
            if doc_pay_ref and doc_pay_ref == _norm(pay.payment_reference):
                signals.append(f"Exact payment reference match ({pay.payment_reference})")
                score += 0.65
            elif _norm(pay.payment_reference) and _norm(pay.payment_reference) in doc_text:
                signals.append(f"Payment reference '{pay.payment_reference}' found in text")
                score += 0.45
            if doc_amt is not None and abs(doc_amt - pay.amount) <= Decimal("0.01"):
                signals.append(f"Payment amount matches ({pay.amount})")
                score += 0.30
            if signals:
                record_suggestions.append(
                    {
                        "evidence_id": doc.id,
                        "document_name": doc.document_name,
                        "record_type": "Payment",
                        "record_id": pay.id,
                        "record_reference": pay.payment_reference,
                        "confidence_score": round(min(1.0, score), 2),
                        "matching_signals": signals,
                        "status": "SUGGESTED" if score >= 0.6 else "NEEDS_REVIEW",
                    }
                )

        doc_del_ref = _norm(data.get("delivery_number") or data.get("challan_number"))
        for delivery in deliveries:
            signals = []
            score = 0.0
            if doc_del_ref and doc_del_ref == _norm(delivery.delivery_number):
                signals.append(f"Exact delivery number match ({delivery.delivery_number})")
                score += 0.70
            elif _norm(delivery.delivery_number) and _norm(delivery.delivery_number) in doc_text:
                signals.append(f"Delivery number '{delivery.delivery_number}' found in text")
                score += 0.50
            if signals:
                record_suggestions.append(
                    {
                        "evidence_id": doc.id,
                        "document_name": doc.document_name,
                        "record_type": "Delivery",
                        "record_id": delivery.id,
                        "record_reference": delivery.delivery_number,
                        "confidence_score": round(min(1.0, score), 2),
                        "matching_signals": signals,
                        "status": "SUGGESTED" if score >= 0.6 else "NEEDS_REVIEW",
                    }
                )

    document_suggestions.sort(key=lambda x: x["confidence_score"], reverse=True)
    record_suggestions.sort(key=lambda x: x["confidence_score"], reverse=True)
    return {
        "status": "success",
        "total_document_suggestions": len(document_suggestions),
        "total_record_suggestions": len(record_suggestions),
        "document_suggestions": document_suggestions,
        "record_suggestions": record_suggestions,
        "note": "Suggestions require explicit authorized human approval before confirmation.",
    }


def apply_suggestion_decision(
    *,
    db: Session,
    organization_id: int,
    actor_email: str,
    source_evidence_id: int,
    target_evidence_id: int,
    relationship_type: str,
    decision: str,
    confidence_score: float | None = None,
    explanation: str | None = None,
) -> dict[str, Any]:
    if source_evidence_id == target_evidence_id:
        raise HTTPException(status_code=400, detail="A document cannot be related to itself")
    rel_type = relationship_type.strip()
    if rel_type not in ALLOWED_RELATIONSHIP_TYPES:
        raise HTTPException(status_code=400, detail="Invalid relationship type")

    src = (
        db.query(Evidence)
        .filter(Evidence.id == source_evidence_id, Evidence.organization_id == organization_id)
        .first()
    )
    dst = (
        db.query(Evidence)
        .filter(Evidence.id == target_evidence_id, Evidence.organization_id == organization_id)
        .first()
    )
    if not src or not dst:
        raise HTTPException(status_code=404, detail="Source or target evidence was not found")

    target_status = "verified" if decision == "CONFIRMED" else "rejected"

    existing = (
        db.query(EvidenceRelationship)
        .filter(
            EvidenceRelationship.organization_id == organization_id,
            EvidenceRelationship.source_evidence_id == source_evidence_id,
            EvidenceRelationship.target_evidence_id == target_evidence_id,
            EvidenceRelationship.relationship_type == rel_type,
        )
        .first()
    )
    if existing:
        old_status = existing.verification_status
        existing.verification_status = target_status
        existing.reviewed_at = func.now()
        if explanation:
            existing.explanation = explanation
        relationship = existing
    else:
        old_status = None
        relationship = EvidenceRelationship(
            organization_id=organization_id,
            source_evidence_id=source_evidence_id,
            target_evidence_id=target_evidence_id,
            relationship_type=rel_type,
            confidence_score=confidence_score,
            explanation=explanation,
            verification_status=target_status,
            reviewed_at=datetime.now(timezone.utc),
        )
        db.add(relationship)
        db.flush()

    create_audit_log(
        db=db,
        action="VERIFY",
        entity_type="EvidenceRelationship",
        entity_id=relationship.id,
        old_values={"verification_status": old_status} if old_status else None,
        new_values={"verification_status": target_status, "decision": decision},
        actor=actor_email,
        details=f"Intelligent relationship suggestion {decision.lower()}",
        organization_id=organization_id,
    )
    db.commit()
    db.refresh(relationship)

    return {
        "status": "success",
        "relationship_id": relationship.id,
        "verification_status": relationship.verification_status,
        "decision": decision,
        "reviewed_by": actor_email,
    }
