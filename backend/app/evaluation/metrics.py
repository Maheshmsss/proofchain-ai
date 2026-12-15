"""Deterministic metrics used by the unified evaluation runner."""

from __future__ import annotations

from statistics import mean
from typing import Any, Iterable


def citation_scores(
    citations: list[dict[str, Any]], expected_doc_ids: Iterable[str]
) -> dict[str, float]:
    """Score a top-k citation list against the documents that should support it.

    Retrieval returns ``top_k`` chunks, so a correct answer usually carries
    additional plausible citations.  Recall (was the expected document found)
    and precision (how many citations were expected) are therefore reported
    separately instead of a single all-or-nothing flag.
    """
    expected = {str(doc_id) for doc_id in expected_doc_ids}
    cited = {
        str(c.get("document_id"))
        for c in citations
        if c.get("document_id") is not None
    }
    if not cited:
        return {
            "citation_recall": 1.0 if not expected else 0.0,
            "citation_precision": 1.0,
            "foreign_citations": 0.0,
            "citation_count": 0.0,
        }
    overlap = cited & expected
    recall = (len(overlap) / len(expected)) if expected else 1.0
    return {
        "citation_recall": recall,
        "citation_precision": len(overlap) / len(cited),
        "foreign_citations": float(len(cited - expected)),
        "citation_count": float(len(cited)),
    }


def term_grounding(answer: str, expected_terms: Iterable[str]) -> float:
    terms = [term for term in expected_terms if term]
    if not terms:
        return 1.0
    lowered = (answer or "").lower()
    return sum(1 for term in terms if term.lower() in lowered) / len(terms)


def refusal_correctness(grounded: bool, should_answer: bool) -> bool:
    return bool(grounded) == bool(should_answer)


def aggregate_numeric(rows: list[dict[str, Any]], key: str) -> dict[str, float | None]:
    values = [float(row[key]) for row in rows if isinstance(row.get(key), (int, float))]
    if not values:
        return {"mean": None, "min": None, "max": None, "count": 0}
    return {
        "mean": round(mean(values), 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
        "count": len(values),
    }


def latency_summary(rows: list[dict[str, Any]]) -> dict[str, float | None]:
    values = sorted(float(row["latency_ms"]) for row in rows if row.get("latency_ms") is not None)
    if not values:
        return {"mean_ms": None, "p50_ms": None, "p95_ms": None, "max_ms": None}
    p50 = values[len(values) // 2]
    p95 = values[min(len(values) - 1, int(len(values) * 0.95))]
    return {
        "mean_ms": round(mean(values), 2),
        "p50_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "max_ms": round(max(values), 2),
    }


def pass_fail(condition: bool) -> str:
    return "pass" if condition else "fail"
