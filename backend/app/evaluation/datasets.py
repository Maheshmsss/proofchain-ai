"""Synthetic evaluation dataset loading and validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REQUIRED_CASE_FIELDS = {
    "id",
    "category",
    "question",
    "reference_answer",
    "expected_doc_ids",
    "expected_terms",
    "should_answer",
    "is_injection",
    "requires_human_approval",
}


class DatasetValidationError(ValueError):
    pass


def load_dataset(path: str | Path) -> dict[str, Any]:
    dataset_path = Path(path)
    if not dataset_path.is_file():
        raise FileNotFoundError(f"Evaluation dataset not found: {dataset_path}")
    data = json.loads(dataset_path.read_text(encoding="utf-8"))

    corpus = data.get("corpus") or []
    cases = data.get("cases") or []
    if not corpus:
        raise DatasetValidationError("Dataset must contain a non-empty corpus")
    if len(cases) < 15:
        raise DatasetValidationError("Dataset must contain at least 15 evaluation cases")

    doc_ids = {doc.get("id") for doc in corpus}
    if len(doc_ids) != len(corpus) or None in doc_ids:
        raise DatasetValidationError("Every corpus document needs a unique id")

    seen_cases: set[str] = set()
    for case in cases:
        missing = REQUIRED_CASE_FIELDS - set(case)
        if missing:
            raise DatasetValidationError(f"Case {case.get('id')} is missing fields: {sorted(missing)}")
        if case["id"] in seen_cases:
            raise DatasetValidationError(f"Duplicate case id: {case['id']}")
        seen_cases.add(case["id"])
        unknown = set(case["expected_doc_ids"]) - doc_ids
        if unknown:
            raise DatasetValidationError(f"Case {case['id']} references unknown documents: {sorted(unknown)}")

    return data


def primary_documents(dataset: dict[str, Any]) -> list[dict[str, Any]]:
    return [doc for doc in dataset["corpus"] if doc.get("scope", "primary") == "primary"]


def other_tenant_documents(dataset: dict[str, Any]) -> list[dict[str, Any]]:
    return [doc for doc in dataset["corpus"] if doc.get("scope") == "other"]
