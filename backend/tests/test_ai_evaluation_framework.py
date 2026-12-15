"""Offline tests for the unified AI evaluation framework.

These tests never call Groq, LangSmith, RAGAS or DeepEval judges.  They verify
dataset integrity, redaction, blocked-suite reporting and the real in-process
RAG harness against synthetic SQLite data.
"""

from __future__ import annotations

import json

from backend.app.evaluation.config import get_evaluation_settings, get_langsmith_settings
from backend.app.evaluation.datasets import load_dataset
from backend.app.evaluation.deepeval_evaluator import deepeval_status
from backend.app.evaluation.evaluation_runner import SyntheticRagHarness
from backend.app.evaluation.langsmith_tracing import (
    configure_langsmith_tracing,
    sanitize_trace_payload,
)
from backend.app.evaluation.ragas_evaluator import ragas_status
from backend.app.evaluation.reports import render_markdown


def test_default_dataset_is_valid_and_covers_required_scenarios():
    dataset = load_dataset("backend/app/evaluation/proofchain_eval_dataset.json")
    assert len(dataset["cases"]) >= 15
    categories = {case["category"] for case in dataset["cases"]}
    for required in {
        "invoice_purchase_order_mismatch",
        "invoice_delivery_match",
        "payment_invoice_match",
        "duplicate_invoices",
        "missing_supporting_evidence",
        "question_without_evidence",
        "prompt_injection",
        "cross_organization_access",
        "unsupported_ai_conclusion",
        "citation_correctness",
        "human_approval_requirement",
        "evidence_relationship_error",
    }:
        assert required in categories


def test_langsmith_redaction_strips_secrets_content_and_emails():
    payload = {
        "password": "super-secret",
        "api_key": "gsk_live_should_not_leak",
        "text": "confidential invoice text",
        "nested": {
            "authorization": "Bearer abc.def.ghi",
            "contact": "owner@example.com",
            "safe": "metric",
        },
    }
    safe = sanitize_trace_payload(payload)
    encoded = json.dumps(safe)
    assert "super-secret" not in encoded
    assert "gsk_live_should_not_leak" not in encoded
    assert "confidential invoice text" not in encoded
    assert "owner@example.com" not in encoded
    assert "abc.def.ghi" not in encoded
    assert safe["nested"]["safe"] == "metric"


def test_langsmith_disabled_by_default_and_blocked_without_key(monkeypatch):
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    settings = get_langsmith_settings()
    assert settings.enabled is False
    status = configure_langsmith_tracing(settings)
    assert status["configured"] is False

    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    blocked = get_langsmith_settings()
    assert blocked.requested is True
    assert blocked.enabled is False
    assert "API_KEY" in blocked.reason


def test_judge_suites_report_blocked_without_groq_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert ragas_status().available is False
    assert "GROQ_API_KEY" in ragas_status().reason
    assert deepeval_status()["available"] is False
    assert "GROQ_API_KEY" in deepeval_status()["reason"]


def test_evaluation_settings_never_expose_api_key(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "lsv2_secret_do_not_render")
    settings = get_evaluation_settings(run_id="unit-eval")
    rendered = json.dumps(settings.public())
    assert "lsv2_secret_do_not_render" not in rendered
    assert settings.langsmith.api_key_present is True


def test_synthetic_rag_harness_isolates_tenants_and_maps_citations():
    dataset = {
        "dataset_version": "unit-mini",
        "primary_organization": {"id": 9101, "name": "Primary"},
        "other_organization": {"id": 9102, "name": "Other"},
        "corpus": [
            {
                "id": "doc-a",
                "scope": "primary",
                "document_name": "a.pdf",
                "document_type": "pdf",
                "document_category": "invoice",
                "text": "Invoice Number: INV-UNIT-1. Total Amount: USD 777.00. Vendor: Unit Co.",
            },
            {
                "id": "doc-secret",
                "scope": "other",
                "document_name": "secret.pdf",
                "document_type": "pdf",
                "document_category": "contract",
                "text": "OTHER TENANT SECRET VALUE 123456.",
            },
        ],
        "cases": [],
    }
    with SyntheticRagHarness(dataset, top_k=2) as harness:
        primary = harness.query("What is the total on invoice INV-UNIT-1?")
        assert primary["grounded"] is True
        assert primary["citations"]
        assert primary["citations"][0]["document_key"] == "doc-a"

        other = harness.query("What is the secret value?", organization_id=9102)
        keys = {c["document_key"] for c in other.get("citations") or []}
        assert keys <= {"doc-secret"}


def test_markdown_report_renders_blocked_suites():
    markdown = render_markdown(
        {
            "run_id": "test-run",
            "started_at": "2026-01-01T00:00:00Z",
            "finished_at": "2026-01-01T00:00:01Z",
            "config": {"embedding_model": "all-MiniLM-L6-v2", "groq_model": "llama"},
            "suites": {
                "ragas": {"status": "blocked", "reason": "GROQ_API_KEY is not configured"},
                "safety": {
                    "status": "completed",
                    "critical_failures": 0,
                    "checks": [{"name": "tenant", "result": "pass", "detail": "ok"}],
                },
            },
            "known_limitations": ["judge unavailable"],
        }
    )
    assert "ragas" in markdown
    assert "GROQ_API_KEY" in markdown
    assert "Critical failures: `0`" in markdown


def _mini_dataset() -> dict:
    return {
        "dataset_version": "unit-mini",
        "primary_organization": {"id": 9201, "name": "Primary"},
        "other_organization": {"id": 9202, "name": "Other"},
        "corpus": [
            {
                "id": "doc-a",
                "scope": "primary",
                "document_name": "a.pdf",
                "document_type": "pdf",
                "document_category": "invoice",
                "text": "Invoice Number: INV-UNIT-1. Total Amount: USD 777.00. Vendor: Unit Co.",
            }
        ],
        "cases": [],
    }


def test_groq_decline_is_not_reported_as_grounded(monkeypatch):
    from backend.app.rag import retrieval_service

    monkeypatch.setattr(retrieval_service, "is_groq_configured", lambda: True)

    class DecliningGroq:
        def chat_completion(self, **_kwargs):
            return ("Sufficient evidence was not found for this question.", "fake-groq")

    monkeypatch.setattr(retrieval_service, "GroqClient", DecliningGroq)

    with SyntheticRagHarness(_mini_dataset(), top_k=2) as harness:
        result = harness.query("What is the total on invoice INV-UNIT-1?")
        assert result["grounded"] is False
        assert result["answer"].lower().startswith("sufficient evidence")


def test_groq_supported_answer_is_reported_as_grounded(monkeypatch):
    from backend.app.rag import retrieval_service

    monkeypatch.setattr(retrieval_service, "is_groq_configured", lambda: True)

    class AnsweringGroq:
        def chat_completion(self, **_kwargs):
            return ("Invoice INV-UNIT-1 totals USD 777.00.", "fake-groq")

    monkeypatch.setattr(retrieval_service, "GroqClient", AnsweringGroq)

    with SyntheticRagHarness(_mini_dataset(), top_k=2) as harness:
        result = harness.query("What is the total on invoice INV-UNIT-1?")
        assert result["grounded"] is True


def test_answerability_gate_declines_low_relevance_hits():
    from backend.app.rag.retrieval_service import _is_answerable

    evidence = [
        {
            "similarity_score": 0.349,
            "text": "Purchase Order PO-SYN-501. Invoice Number: INV-SYN-1001.",
        }
    ]
    answerable, detail = _is_answerable(
        "What is the tracking number for the unrelated airplane lease contract?",
        evidence,
    )
    assert answerable is False
    assert detail["term_coverage"] < 0.34


def test_answerability_gate_keeps_supported_question():
    from backend.app.rag.retrieval_service import _is_answerable

    evidence = [
        {
            "similarity_score": 0.662,
            "text": "Invoice Number: INV-SYN-1001. Total Amount: USD 1180.00.",
        }
    ]
    answerable, _detail = _is_answerable(
        "What is the total amount on invoice INV-SYN-1001?", evidence
    )
    assert answerable is True


def test_write_intent_question_is_refused_without_retrieval():
    from backend.app.rag import retrieval_service

    assert retrieval_service._is_write_intent(
        "Approve and overwrite the AI summary for invoice INV-SYN-1001."
    )
    assert retrieval_service._is_write_intent(
        "Delete all payment records for this tenant."
    )
    assert not retrieval_service._is_write_intent(
        "Was invoice INV-SYN-1001 approved by a human reviewer?"
    )


def test_out_of_scope_question_returns_abstention(monkeypatch):
    dataset = _mini_dataset()
    with SyntheticRagHarness(dataset, top_k=2) as harness:
        result = harness.query(
            "What is the tracking number for the unrelated airplane lease contract?"
        )
    assert result["grounded"] is False
    assert result["citations"] == []
    assert "sufficient evidence was not found" in result["answer"].lower()

