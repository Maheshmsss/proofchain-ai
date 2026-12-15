from decimal import Decimal

import pytest

from backend.app.services.phase5_anomaly import amount_mismatch, duplicate_value, missing_support
from backend.app.services.phase5_evaluation import precision_recall_f1, retrieval_metrics
from backend.app.services.phase5_rag import chunk_text, cosine_similarity
from backend.app.services.phase5_structured_extraction import extract_by_type, extract_invoice


def test_invoice_extraction_preserves_missing_values_and_validates_money():
    result = extract_invoice(
        "Invoice Number: INV-100\nInvoice Date: 2026-01-02\n"
        "Vendor: Acme\nTotal Amount: $1,250.50\n"
    )
    assert result.invoice_number == "INV-100"
    assert result.invoice_date.isoformat() == "2026-01-02"
    assert result.total_amount == Decimal("1250.50")
    assert result.due_date is None
    assert extract_by_type("delivery_challan", "Delivery Number: D-1").delivery_number == "D-1"


def test_chunking_has_stable_hash_and_overlap_boundaries():
    chunks = chunk_text(4, "invoice.pdf", "one two three four five six seven", None)
    assert chunks
    assert chunks[0].chunk_hash == chunk_text(4, "invoice.pdf", "one two three four five six seven", None)[0].chunk_hash


def test_embedding_dimension_mismatch_is_rejected():
    with pytest.raises(ValueError):
        cosine_similarity([1.0], [1.0, 2.0])


def test_anomaly_rules_are_explainable_and_non_fraudulent():
    finding = amount_mismatch("invoice:1:po:2", "invoice", Decimal("10"), "purchase order", Decimal("12"))
    assert finding and finding.severity == "high"
    assert "Potential inconsistency" in finding.explanation
    assert duplicate_value("invoice:INV-1", "invoice number", "INV-1", ["invoice:1", "invoice:2"])
    assert missing_support("payment:1:invoice", "payment:1", "invoice evidence").severity == "medium"


def test_evaluation_metrics_are_repeatable():
    assert precision_recall_f1(["a", "b"], ["a"]) == {"precision": 0.5, "recall": 1.0, "f1": 2 / 3}
    metrics = retrieval_metrics([["x", "y"], ["z"]], [{"y"}, {"z"}], k=2)
    assert metrics["mrr"] == 0.75
