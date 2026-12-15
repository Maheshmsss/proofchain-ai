"""Deterministic, explainable, organization-scoped anomaly detection service."""

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from backend.app.models.customer import Customer
from backend.app.models.delivery import Delivery
from backend.app.models.evidence import Evidence
from backend.app.models.invoice import Invoice
from backend.app.models.payment import Payment
from backend.app.models.phase5 import AnomalyFinding, DocumentMetadata, StructuredExtraction
from backend.app.models.purchase_order import PurchaseOrder
from backend.app.reconciliation.missing_proof_service import detect_missing_proof_for_purchase_order
from backend.app.services.audit_service import create_audit_log
from backend.app.services.document_ingestion_service import has_table
from backend.app.services.phase5_anomaly import amount_mismatch, duplicate_value, missing_support

RULE_VERSION = "phase5-deterministic-1.0"


def _ensure_anomaly_table(db: Session) -> None:
    if not has_table(db, "anomaly_findings"):
        raise HTTPException(
            status_code=503,
            detail="Phase 5 anomaly_findings table is not migrated yet. Apply Migration 002 first.",
        )


def _record_finding(
    *,
    db: Session,
    organization_id: int,
    finding_key: str,
    category: str,
    severity: str,
    explanation: str,
    source_payload: dict[str, Any],
) -> tuple[AnomalyFinding, bool]:
    existing = (
        db.query(AnomalyFinding)
        .filter(
            AnomalyFinding.organization_id == organization_id,
            AnomalyFinding.finding_key == finding_key,
        )
        .first()
    )
    payload = {"category": category, "detection_method": "deterministic_rule", **source_payload}
    if existing:
        existing.severity = severity
        existing.explanation = explanation
        existing.source_json = json.dumps(payload, default=str, ensure_ascii=False)
        existing.rule_version = RULE_VERSION
        return existing, False

    row = AnomalyFinding(
        organization_id=organization_id,
        finding_key=finding_key,
        severity=severity,
        explanation=explanation,
        source_json=json.dumps(payload, default=str, ensure_ascii=False),
        rule_version=RULE_VERSION,
        status="open",
    )
    db.add(row)
    return row, True


def run_anomaly_scan(
    *,
    db: Session,
    organization_id: int,
    actor_email: str,
    include_evidence_checks: bool = True,
) -> dict[str, Any]:
    _ensure_anomaly_table(db)

    customers = {
        c.id: c
        for c in db.query(Customer).filter(Customer.organization_id == organization_id).all()
    }
    pos = {
        p.id: p
        for p in db.query(PurchaseOrder).filter(PurchaseOrder.organization_id == organization_id).all()
    }
    invoices = db.query(Invoice).filter(Invoice.organization_id == organization_id).all()
    payments = db.query(Payment).filter(Payment.organization_id == organization_id).all()
    deliveries = db.query(Delivery).filter(Delivery.organization_id == organization_id).all()
    evidences = db.query(Evidence).filter(Evidence.organization_id == organization_id).all()

    created_count = 0
    updated_count = 0
    detected_rows: list[AnomalyFinding] = []

    def emit(
        key: str,
        category: str,
        severity: str,
        explanation: str,
        source_payload: dict[str, Any],
    ) -> None:
        nonlocal created_count, updated_count
        row, is_new = _record_finding(
            db=db,
            organization_id=organization_id,
            finding_key=key,
            category=category,
            severity=severity,
            explanation=explanation,
            source_payload=source_payload,
        )
        if is_new:
            created_count += 1
        else:
            updated_count += 1
        detected_rows.append(row)

    # 1. Invoice checks
    inv_by_number: dict[str, list[Invoice]] = defaultdict(list)
    payments_by_invoice: dict[int, list[Payment]] = defaultdict(list)
    for pay in payments:
        payments_by_invoice[pay.invoice_id].append(pay)

    for inv in invoices:
        inv_by_number[inv.invoice_number.strip().casefold()].append(inv)
        if inv.due_date < inv.invoice_date:
            emit(
                f"invoice:{inv.id}:invalid_due_date",
                "invoice_date_inconsistency",
                "medium",
                f"Potential inconsistency: Invoice {inv.invoice_number} due date ({inv.due_date}) precedes invoice date ({inv.invoice_date}); requires review.",
                {
                    "entity_type": "Invoice",
                    "entity_id": inv.id,
                    "expected_value": f">= {inv.invoice_date}",
                    "actual_value": str(inv.due_date),
                    "supporting_records": [f"Invoice:{inv.invoice_number}"],
                    "supporting_documents": [],
                    "page_references": [],
                },
            )

        if inv.purchase_order_id and inv.purchase_order_id in pos:
            po = pos[inv.purchase_order_id]
            mismatch = amount_mismatch(
                f"invoice:{inv.id}:po:{po.id}:amount",
                f"Invoice {inv.invoice_number}",
                inv.total_amount,
                f"PO {po.po_number}",
                po.total_amount,
            )
            if mismatch:
                emit(
                    mismatch.finding_key,
                    "invoice_po_amount_mismatch",
                    mismatch.severity,
                    f"{mismatch.explanation} Requires review.",
                    {
                        "entity_type": "Invoice",
                        "entity_id": inv.id,
                        "expected_value": str(po.total_amount),
                        "actual_value": str(inv.total_amount),
                        "supporting_records": [f"Invoice:{inv.invoice_number}", f"PO:{po.po_number}"],
                        "supporting_documents": [],
                        "page_references": [],
                    },
                )

        inv_payments = payments_by_invoice.get(inv.id, [])
        if inv_payments:
            paid_sum = sum((p.amount for p in inv_payments), Decimal("0"))
            if paid_sum > inv.total_amount + Decimal("0.01"):
                emit(
                    f"invoice:{inv.id}:overpayment",
                    "payment_amount_mismatch",
                    "high",
                    f"Potential inconsistency: total payments ({paid_sum}) exceed invoice {inv.invoice_number} total ({inv.total_amount}); requires review.",
                    {
                        "entity_type": "Invoice",
                        "entity_id": inv.id,
                        "expected_value": str(inv.total_amount),
                        "actual_value": str(paid_sum),
                        "supporting_records": [f"Invoice:{inv.invoice_number}"]
                        + [f"Payment:{p.payment_reference}" for p in inv_payments],
                        "supporting_documents": [],
                        "page_references": [],
                    },
                )
            for pay in inv_payments:
                if pay.payment_date < inv.invoice_date:
                    emit(
                        f"payment:{pay.id}:date_before_invoice",
                        "payment_date_inconsistency",
                        "medium",
                        f"Potential inconsistency: payment {pay.payment_reference} date ({pay.payment_date}) precedes invoice {inv.invoice_number} date ({inv.invoice_date}); requires review.",
                        {
                            "entity_type": "Payment",
                            "entity_id": pay.id,
                            "expected_value": f">= {inv.invoice_date}",
                            "actual_value": str(pay.payment_date),
                            "supporting_records": [f"Payment:{pay.payment_reference}", f"Invoice:{inv.invoice_number}"],
                            "supporting_documents": [],
                            "page_references": [],
                        },
                    )

        if include_evidence_checks and not any(e.invoice_id == inv.id for e in evidences):
            supp = missing_support(
                f"invoice:{inv.id}:missing_evidence",
                f"Invoice {inv.invoice_number}",
                "uploaded invoice document",
            )
            emit(
                supp.finding_key,
                "missing_invoice_evidence",
                supp.severity,
                f"{supp.explanation} Requires review.",
                {
                    "entity_type": "Invoice",
                    "entity_id": inv.id,
                    "expected_value": "At least 1 linked Evidence document",
                    "actual_value": "0 documents",
                    "supporting_records": [f"Invoice:{inv.invoice_number}"],
                    "supporting_documents": [],
                    "page_references": [],
                },
            )

    for num_key, group in inv_by_number.items():
        if len(group) > 1:
            dup = duplicate_value(
                f"invoice:dup:{num_key}",
                "invoice number",
                group[0].invoice_number,
                [f"Invoice#{item.id}" for item in group],
            )
            if dup:
                emit(
                    dup.finding_key,
                    "duplicate_invoice_number",
                    "critical",
                    dup.explanation,
                    {
                        "entity_type": "Invoice",
                        "entity_id": group[0].id,
                        "expected_value": "1 invoice per number",
                        "actual_value": f"{len(group)} invoices",
                        "supporting_records": list(dup.sources),
                        "supporting_documents": [],
                        "page_references": [],
                    },
                )

    # 2. Delivery vs PO quantity checks & PO missing proof
    for delivery in deliveries:
        po = pos.get(delivery.purchase_order_id)
        if po and po.total_quantity is not None:
            if Decimal(delivery.quantity_delivered) != po.total_quantity:
                emit(
                    f"delivery:{delivery.id}:po:{po.id}:qty",
                    "delivery_quantity_mismatch",
                    "high",
                    f"Potential inconsistency: Delivery {delivery.delivery_number} quantity ({delivery.quantity_delivered}) differs from PO {po.po_number} quantity ({po.total_quantity}); requires review.",
                    {
                        "entity_type": "Delivery",
                        "entity_id": delivery.id,
                        "expected_value": str(po.total_quantity),
                        "actual_value": str(delivery.quantity_delivered),
                        "supporting_records": [f"Delivery:{delivery.delivery_number}", f"PO:{po.po_number}"],
                        "supporting_documents": [],
                        "page_references": [],
                    },
                )

    if include_evidence_checks:
        for po in pos.values():
            mp = detect_missing_proof_for_purchase_order(db, po.id, organization_id)
            missing_reqs = mp.get("missing_proof_analysis", {}).get("missing_required", [])
            if missing_reqs:
                emit(
                    f"po:{po.id}:missing_required_proof",
                    "missing_supporting_evidence",
                    "medium",
                    f"Potential inconsistency: PO {po.po_number} is missing required supporting documents ({', '.join(missing_reqs)}); requires review.",
                    {
                        "entity_type": "PurchaseOrder",
                        "entity_id": po.id,
                        "expected_value": "purchase_order, invoice, delivery_challan",
                        "actual_value": f"missing: {', '.join(missing_reqs)}",
                        "supporting_records": [f"PO:{po.po_number}"],
                        "supporting_documents": [d["document_name"] for d in mp.get("documents", [])],
                        "page_references": [],
                    },
                )

        # 3. Structured extraction vs linked business record checks
        if has_table(db, "structured_extractions"):
            extractions = (
                db.query(StructuredExtraction)
                .filter(StructuredExtraction.organization_id == organization_id)
                .all()
            )
            doc_map = {e.id: e for e in evidences}
            for ext in extractions:
                doc = doc_map.get(ext.document_id)
                if not doc:
                    continue
                try:
                    payload = json.loads(ext.payload_json)
                except Exception:
                    continue
                if doc.invoice_id:
                    inv = next((i for i in invoices if i.id == doc.invoice_id), None)
                    if inv and payload.get("total_amount") is not None:
                        try:
                            ext_amt = Decimal(str(payload["total_amount"]))
                        except (InvalidOperation, ValueError):
                            ext_amt = None
                        if ext_amt is not None and abs(ext_amt - inv.total_amount) > Decimal("0.01"):
                            emit(
                                f"evidence:{doc.id}:invoice:{inv.id}:amount",
                                "document_invoice_amount_mismatch",
                                "high",
                                f"Potential inconsistency: extracted amount ({ext_amt}) in {doc.document_name} differs from Invoice {inv.invoice_number} ({inv.total_amount}); requires review.",
                                {
                                    "entity_type": "Evidence",
                                    "entity_id": doc.id,
                                    "evidence_id": doc.id,
                                    "expected_value": str(inv.total_amount),
                                    "actual_value": str(ext_amt),
                                    "supporting_records": [f"Invoice:{inv.invoice_number}"],
                                    "supporting_documents": [doc.document_name],
                                    "page_references": [1],
                                },
                            )
                    if inv and payload.get("customer_name"):
                        cust = customers.get(inv.customer_id)
                        if cust and cust.company_name.strip().casefold() != str(payload["customer_name"]).strip().casefold():
                            emit(
                                f"evidence:{doc.id}:invoice:{inv.id}:vendor_conflict",
                                "inconsistent_party_name",
                                "medium",
                                f"Potential inconsistency: extracted customer '{payload['customer_name']}' in {doc.document_name} differs from '{cust.company_name}'; requires review.",
                                {
                                    "entity_type": "Evidence",
                                    "entity_id": doc.id,
                                    "evidence_id": doc.id,
                                    "expected_value": cust.company_name,
                                    "actual_value": str(payload["customer_name"]),
                                    "supporting_records": [f"Invoice:{inv.invoice_number}"],
                                    "supporting_documents": [doc.document_name],
                                    "page_references": [1],
                                },
                            )

    db.flush()
    create_audit_log(
        db=db,
        action="ANOMALY_SCAN",
        entity_type="AnomalyFinding",
        entity_id=detected_rows[0].id if detected_rows else None,
        new_values={"created": created_count, "updated": updated_count, "total_detected": len(detected_rows)},
        actor=actor_email,
        details=f"Completed anomaly scan ({len(detected_rows)} finding(s))",
        organization_id=organization_id,
    )
    db.commit()
    for row in detected_rows:
        db.refresh(row)

    return {
        "status": "completed",
        "created": created_count,
        "updated": updated_count,
        "total_findings": len(detected_rows),
        "findings": [serialize_anomaly(row) for row in detected_rows],
    }


def list_anomalies(
    *,
    db: Session,
    organization_id: int,
    status: str | None = None,
    severity: str | None = None,
) -> list[dict[str, Any]]:
    if not has_table(db, "anomaly_findings"):
        return []
    query = db.query(AnomalyFinding).filter(AnomalyFinding.organization_id == organization_id)
    if status:
        query = query.filter(AnomalyFinding.status == status)
    if severity:
        query = query.filter(AnomalyFinding.severity == severity)
    rows = query.order_by(AnomalyFinding.id.desc()).all()
    return [serialize_anomaly(row) for row in rows]


def review_anomaly(
    *,
    db: Session,
    finding_id: int,
    organization_id: int,
    actor_email: str,
    status: str,
    review_notes: str | None = None,
) -> dict[str, Any]:
    _ensure_anomaly_table(db)
    row = (
        db.query(AnomalyFinding)
        .filter(
            AnomalyFinding.id == finding_id,
            AnomalyFinding.organization_id == organization_id,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Anomaly finding not found")

    old_status = row.status
    source_blob = json.loads(row.source_json) if row.source_json else {}
    if review_notes:
        source_blob["review_notes"] = review_notes
    row.source_json = json.dumps(source_blob, ensure_ascii=False)
    row.status = status
    row.reviewed_by = actor_email
    row.reviewed_at = datetime.now(timezone.utc)

    create_audit_log(
        db=db,
        action="ANOMALY_REVIEW",
        entity_type="AnomalyFinding",
        entity_id=row.id,
        old_values={"status": old_status},
        new_values={"status": status, "review_notes": review_notes},
        actor=actor_email,
        details=f"Anomaly finding marked {status}",
        organization_id=organization_id,
    )
    db.commit()
    db.refresh(row)
    return serialize_anomaly(row)


def serialize_anomaly(row: AnomalyFinding) -> dict[str, Any]:
    source = json.loads(row.source_json) if row.source_json else {}
    return {
        "id": row.id,
        "entity_type": source.get("entity_type", "Record"),
        "entity_id": int(source.get("entity_id") or 0),
        "evidence_id": source.get("evidence_id"),
        "rule_code": row.finding_key,
        "severity": row.severity,
        "title": source.get("category", row.finding_key),
        "explanation": row.explanation,
        "evidence_refs": source,
        "model_version": row.rule_version,
        "status": row.status,
        "reviewed_by": row.reviewed_by,
        "review_notes": source.get("review_notes"),
        "reviewed_at": row.reviewed_at,
        "created_at": row.detected_at,
    }
