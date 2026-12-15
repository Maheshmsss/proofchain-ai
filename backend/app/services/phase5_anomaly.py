"""Deterministic, explainable anomaly rules. Findings are not fraud conclusions."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Anomaly:
    finding_key: str
    severity: str
    explanation: str
    sources: tuple[str, ...]
    rule_version: str = "deterministic-1"


def amount_mismatch(key: str, left_name: str, left: Decimal, right_name: str, right: Decimal, tolerance: Decimal = Decimal("0.01")) -> Anomaly | None:
    if abs(left - right) <= tolerance:
        return None
    return Anomaly(key, "high", f"Potential inconsistency: {left_name} ({left}) differs from {right_name} ({right}).", (left_name, right_name))


def duplicate_value(key: str, field_name: str, value: str, record_names: list[str]) -> Anomaly | None:
    if len(record_names) < 2:
        return None
    return Anomaly(key, "high", f"Potential duplicate {field_name} '{value}' requires review.", tuple(record_names))


def missing_support(key: str, subject: str, required: str) -> Anomaly:
    return Anomaly(key, "medium", f"Supporting evidence for {subject} is missing: {required}.", (subject,))
