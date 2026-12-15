"""Offline metric helpers for the version-controlled synthetic evaluation set."""

from __future__ import annotations

from collections.abc import Iterable


def precision_recall_f1(predicted: Iterable[str], expected: Iterable[str]) -> dict[str, float]:
    predicted_set, expected_set = set(predicted), set(expected)
    true_positive = len(predicted_set & expected_set)
    precision = true_positive / len(predicted_set) if predicted_set else 0.0
    recall = true_positive / len(expected_set) if expected_set else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def reciprocal_rank(results: list[str], expected: str) -> float:
    try:
        return 1.0 / (results.index(expected) + 1)
    except ValueError:
        return 0.0


def retrieval_metrics(results: list[list[str]], expected: list[set[str]], k: int = 5) -> dict[str, float]:
    if len(results) != len(expected):
        raise ValueError("Results and expected labels must have equal length")
    if not results:
        return {"precision_at_k": 0.0, "recall_at_k": 0.0, "mrr": 0.0}
    precision = sum(len(set(items[:k]) & labels) / k for items, labels in zip(results, expected)) / len(results)
    recall = sum(len(set(items[:k]) & labels) / len(labels) if labels else 0.0 for items, labels in zip(results, expected)) / len(results)
    mrr = sum(reciprocal_rank(items, next(iter(labels)) if labels else "") for items, labels in zip(results, expected)) / len(results)
    return {"precision_at_k": precision, "recall_at_k": recall, "mrr": mrr}
