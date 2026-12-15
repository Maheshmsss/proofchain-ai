
from backend.app.reconciliation.evidence_requirements import (
    REQUIRED_EVIDENCE,
    CONDITIONAL_EVIDENCE,
    OPTIONAL_EVIDENCE
)


def detect_missing_evidence(available_evidence: list[str]) -> dict:

    # Convert available evidence into a set
    available = set(available_evidence)

    # Find required documents that are missing
    missing_required = [
        evidence
        for evidence in REQUIRED_EVIDENCE
        if evidence not in available
    ]

    # Find available optional and conditional documents
    available_conditional = [
        evidence
        for evidence in CONDITIONAL_EVIDENCE
        if evidence in available
    ]

    available_optional = [
        evidence
        for evidence in OPTIONAL_EVIDENCE
        if evidence in available
    ]

    return {
        "missing_required": missing_required,
        "available_conditional": available_conditional,
        "available_optional": available_optional,
        "is_complete": len(missing_required) == 0
    }
