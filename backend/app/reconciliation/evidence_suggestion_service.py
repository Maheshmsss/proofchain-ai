
import json
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from backend.app.models.evidence import Evidence
from backend.app.models.evidence_relationship import EvidenceRelationship


def read_data(evidence):
    if not evidence.extracted_data:
        return {}

    try:
        data = json.loads(evidence.extracted_data)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def clean(value):
    if value is None:
        return None
    return " ".join(str(value).strip().casefold().split())


def compare_text(field, first, second, weight):
    if first is None or second is None:
        result = "not_checked"
    else:
        result = (
            "match"
            if clean(first) == clean(second)
            else "mismatch"
        )

    return {
        "check": field,
        "result": result,
        "weight": weight,
        "first_value": first,
        "second_value": second
    }


def compare_amount(field, first, second, weight):
    if first is None or second is None:
        result = "not_checked"
    else:
        try:
            result = (
                "match"
                if abs(
                    Decimal(str(first)) - Decimal(str(second))
                ) <= Decimal("0.01")
                else "mismatch"
            )
        except (InvalidOperation, ValueError):
            result = "not_checked"

    return {
        "check": field,
        "result": result,
        "weight": weight,
        "first_value": first,
        "second_value": second
    }


def calculate_confidence(checks, score_cap=1.0):
    """
    Weighted heuristic score.

    Missing fields receive no matching points.
    The denominator includes all expected field weights.
    """
    total_weight = sum(item["weight"] for item in checks)

    if total_weight == 0:
        return 0.0

    matched_weight = sum(
        item["weight"]
        for item in checks
        if item["result"] == "match"
    )

    score = matched_weight / total_weight

    return round(min(score, score_cap), 2)


def relationship_exists(db, first_id, second_id, relationship_type, organization_id):
    return db.query(EvidenceRelationship).filter(
        EvidenceRelationship.organization_id == organization_id,
        EvidenceRelationship.relationship_type == relationship_type,
        (
            (
                (EvidenceRelationship.source_evidence_id == first_id) &
                (EvidenceRelationship.target_evidence_id == second_id)
            ) |
            (
                (EvidenceRelationship.source_evidence_id == second_id) &
                (EvidenceRelationship.target_evidence_id == first_id)
            )
        )
    ).first() is not None


def build_suggestion(
    first,
    second,
    relationship_type,
    checks,
    score_cap=1.0
):
    score = calculate_confidence(checks, score_cap)

    matched = sum(
        item["result"] == "match" for item in checks
    )

    mismatched = sum(
        item["result"] == "mismatch" for item in checks
    )

    missing = sum(
        item["result"] == "not_checked" for item in checks
    )

    return {
        "source_evidence_id": first.id,
        "source_document": first.document_name,
        "source_category": first.document_category,
        "target_evidence_id": second.id,
        "target_document": second.document_name,
        "target_category": second.document_category,
        "suggested_relationship_type": relationship_type,
        "confidence_score": score,
        "matched_checks": matched,
        "mismatched_checks": mismatched,
        "missing_checks": missing,
        "checks": checks,
        "explanation": (
            "Some extracted fields conflict."
            if mismatched
            else (
                "All available comparison fields match."
                if matched and not missing
                else "Some comparison fields are missing."
            )
        ),
        "suggestion_status": "requires_human_review"
    }


def suggest_evidence_relationships(db: Session, organization_id: int):
    records = db.query(Evidence).filter(
        Evidence.organization_id == organization_id
    ).order_by(Evidence.id.asc()).all()

    invoices = [
        item for item in records
        if (item.document_category or "").casefold() == "invoice"
    ]

    purchase_orders = [
        item for item in records
        if (item.document_category or "").casefold() == "purchase_order"
    ]

    challans = [
        item for item in records
        if (item.document_category or "").casefold() == "delivery_challan"
    ]

    suggestions = []

    # Invoice versus Purchase Order
    for invoice in invoices:
        invoice_data = read_data(invoice)

        for po in purchase_orders:
            relationship_type = "invoice_matches_purchase_order"

            if relationship_exists(
                db, invoice.id, po.id, relationship_type, organization_id
            ):
                continue

            po_data = read_data(po)

            checks = [
                compare_amount(
                    "invoice_total_vs_purchase_order_total",
                    invoice_data.get("total_amount"),
                    po_data.get("total_amount"),
                    1.0
                )
            ]

            # Amount alone is weak evidence; cap this score.
            suggestion = build_suggestion(
                invoice,
                po,
                relationship_type,
                checks,
                score_cap=0.50
            )

            if suggestion["matched_checks"] or suggestion["mismatched_checks"]:
                suggestions.append(suggestion)

    # Delivery Challan versus Purchase Order
    for challan in challans:
        challan_data = read_data(challan)

        for po in purchase_orders:
            relationship_type = "delivery_challan_confirms_purchase_order"

            if relationship_exists(
                db, challan.id, po.id, relationship_type, organization_id
            ):
                continue

            po_data = read_data(po)

            checks = [
                compare_text(
                    "po_number",
                    challan_data.get("po_number"),
                    po_data.get("po_number"),
                    0.40
                ),
                compare_text(
                    "buyer",
                    challan_data.get("buyer"),
                    po_data.get("buyer"),
                    0.30
                ),
                compare_text(
                    "supplier",
                    challan_data.get("supplier"),
                    po_data.get("supplier"),
                    0.30
                )
            ]

            suggestion = build_suggestion(
                challan,
                po,
                relationship_type,
                checks
            )

            if suggestion["matched_checks"] or suggestion["mismatched_checks"]:
                suggestions.append(suggestion)

    suggestions.sort(
        key=lambda item: item["confidence_score"],
        reverse=True
    )

    return {
        "status": "success",
        "total_suggestions": len(suggestions),
        "suggestions": suggestions,
        "note": (
            "Confidence scores are weighted heuristic scores, "
            "not probabilities. Missing fields receive no matching "
            "points. Invoice-Purchase Order scores are capped at "
            "0.50 because only amount comparison is currently available. "
            "Human review is required. No relationships were created "
            "or verified."
        )
    }
