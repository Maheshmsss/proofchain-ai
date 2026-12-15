
import json
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from backend.app.models.evidence import Evidence
from backend.app.models.evidence_relationship import EvidenceRelationship


def normalize(value):
    """Normalize text before comparing it."""
    if value is None:
        return None

    return " ".join(str(value).strip().casefold().split())


def load_extracted_data(evidence):
    """Safely read extracted JSON data from an evidence record."""
    if not evidence.extracted_data:
        return {}

    try:
        data = json.loads(evidence.extracted_data)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def compare_text(check_name, first, second):
    if first is None or second is None:
        return {
            "check": check_name,
            "result": "not_checked",
            "reason": "One or both values are missing.",
            "first_value": first,
            "second_value": second
        }

    matched = normalize(first) == normalize(second)

    return {
        "check": check_name,
        "result": "match" if matched else "mismatch",
        "first_value": first,
        "second_value": second
    }


def compare_amount(check_name, first, second):
    if first is None or second is None:
        return {
            "check": check_name,
            "result": "not_checked",
            "reason": "One or both amounts are missing.",
            "first_value": first,
            "second_value": second
        }

    try:
        first_amount = Decimal(str(first))
        second_amount = Decimal(str(second))
    except (InvalidOperation, ValueError):
        return {
            "check": check_name,
            "result": "not_checked",
            "reason": "An amount could not be interpreted as a number.",
            "first_value": first,
            "second_value": second
        }

    matched = abs(first_amount - second_amount) <= Decimal("0.01")

    return {
        "check": check_name,
        "result": "match" if matched else "mismatch",
        "first_value": str(first_amount),
        "second_value": str(second_amount)
    }


def validate_evidence_relationship(
    db: Session,
    relationship_id: int,
    organization_id: int,
):
    relationship = (
        db.query(EvidenceRelationship)
        .filter(EvidenceRelationship.id == relationship_id,
                EvidenceRelationship.organization_id == organization_id)
        .first()
    )

    if relationship is None:
        return {
            "status": "error",
            "message": "Evidence relationship not found."
        }

    source = db.query(Evidence).filter(
        Evidence.id == relationship.source_evidence_id,
        Evidence.organization_id == organization_id,
    ).first()

    target = db.query(Evidence).filter(
        Evidence.id == relationship.target_evidence_id,
        Evidence.organization_id == organization_id,
    ).first()

    if source is None or target is None:
        return {
            "status": "error",
            "message": "Source or target evidence was not found."
        }

    source_data = load_extracted_data(source)
    target_data = load_extracted_data(target)

    source_category = (source.document_category or "").casefold()
    target_category = (target.document_category or "").casefold()

    checks = []

    categories = {source_category, target_category}

    # Invoice and Purchase Order comparison
    if categories == {"invoice", "purchase_order"}:
        invoice = source_data if source_category == "invoice" else target_data
        po = source_data if source_category == "purchase_order" else target_data

        checks.append(compare_amount(
            "invoice_total_vs_purchase_order_total",
            invoice.get("total_amount"),
            po.get("total_amount")
        ))

    # Delivery Challan and Purchase Order comparison
    elif categories == {"delivery_challan", "purchase_order"}:
        challan = (
            source_data
            if source_category == "delivery_challan"
            else target_data
        )
        po = (
            source_data
            if source_category == "purchase_order"
            else target_data
        )

        checks.extend([
            compare_text(
                "purchase_order_number",
                challan.get("po_number"),
                po.get("po_number")
            ),
            compare_text(
                "buyer",
                challan.get("buyer"),
                po.get("buyer")
            ),
            compare_text(
                "supplier",
                challan.get("supplier"),
                po.get("supplier")
            )
        ])

    # Invoice and Delivery Challan comparison
    elif categories == {"invoice", "delivery_challan"}:
        checks.append({
            "check": "invoice_vs_delivery_challan",
            "result": "not_checked",
            "reason": (
                "The current invoice extractor and delivery challan "
                "extractor do not provide a reliable common invoice "
                "reference or amount for direct comparison."
            )
        })

    else:
        checks.append({
            "check": "document_category_compatibility",
            "result": "not_checked",
            "reason": (
                "Automatic consistency checks are not yet implemented "
                "for this document category combination."
            )
        })

    mismatches = [
        check for check in checks
        if check["result"] == "mismatch"
    ]

    checked = [
        check for check in checks
        if check["result"] in ("match", "mismatch")
    ]

    if mismatches:
        consistency = "inconsistent"
    elif checked:
        consistency = "consistent"
    else:
        consistency = "insufficient_data"

    return {
        "status": "success",
        "relationship_id": relationship.id,
        "relationship_type": relationship.relationship_type,
        "verification_status": relationship.verification_status,
        "consistency": consistency,
        "total_checks": len(checks),
        "matched_checks": sum(
            check["result"] == "match" for check in checks
        ),
        "mismatched_checks": len(mismatches),
        "checks": checks,
        "note": (
            "This is an automated consistency check, not proof that "
            "the relationship is genuine. Human review is required."
        )
    }
