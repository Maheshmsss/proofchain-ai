"""RAGAS evaluation against ProofChain AI retrieval answers.

The adapter uses the existing Groq model through its OpenAI-compatible endpoint
and the existing Sentence Transformers encoder.  It never substitutes an
invented judge: without ``GROQ_API_KEY`` the suite reports ``blocked`` with the
exact missing dependency and produces no scores.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.app.core.config import get_ai_timeout, get_groq_api_key, get_groq_model
from backend.app.evaluation.config import EvaluationSettings
from backend.app.services.phase5_rag import get_embedding_provider

RAGAS_METRIC_NAMES = (
    "faithfulness",
    "answer_relevancy",
    "llm_context_precision_without_reference",
    "context_recall",
    "nv_context_relevance",
)


@dataclass
class RagasStatus:
    available: bool
    reason: str
    llm_model: str
    embedding_model: str


def ragas_status() -> RagasStatus:
    try:
        import ragas  # noqa: F401, PLC0415
    except ImportError as error:
        return RagasStatus(False, f"ragas import failed: {error}", get_groq_model(), "unknown")
    if not get_groq_api_key():
        return RagasStatus(
            False,
            "GROQ_API_KEY is not configured; RAGAS requires an LLM judge",
            get_groq_model(),
            get_embedding_provider().model_name,
        )
    return RagasStatus(True, "ready", get_groq_model(), get_embedding_provider().model_name)


class ProofChainSentenceEmbeddings:
    """LangChain-compatible adapter over the project's embedding provider."""

    def __init__(self):
        self.provider = get_embedding_provider()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.provider.encode(list(texts))

    def embed_query(self, text: str) -> list[float]:
        return self.provider.encode([text])[0]


def _build_llm():
    from langchain_openai import ChatOpenAI  # noqa: PLC0415
    from ragas.llms import LangchainLLMWrapper  # noqa: PLC0415

    chat = ChatOpenAI(
        model=get_groq_model(),
        api_key=get_groq_api_key(),
        base_url="https://api.groq.com/openai/v1",
        temperature=0.0,
        timeout=get_ai_timeout(),
        max_retries=2,
    )
    return LangchainLLMWrapper(chat)


def _build_embeddings():
    from langchain_core.embeddings import Embeddings  # noqa: PLC0415
    from ragas.embeddings import LangchainEmbeddingsWrapper  # noqa: PLC0415

    class _Adapter(Embeddings):
        def __init__(self):
            self.inner = ProofChainSentenceEmbeddings()

        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            return self.inner.embed_documents(texts)

        def embed_query(self, text: str) -> list[float]:
            return self.inner.embed_query(text)

    return LangchainEmbeddingsWrapper(_Adapter())


def _dataset_from_rows(rows: list[dict[str, Any]]):
    from ragas import EvaluationDataset  # noqa: PLC0415
    from ragas.dataset_schema import SingleTurnSample  # noqa: PLC0415

    samples = [
        SingleTurnSample(
            user_input=row["question"],
            retrieved_contexts=list(row.get("contexts") or []),
            response=row["answer"],
            reference=row["reference"],
        )
        for row in rows
    ]
    return EvaluationDataset(samples=samples)


def run_ragas_evaluation(
    rows: list[dict[str, Any]],
    *,
    settings: EvaluationSettings | None = None,
    llm: Any | None = None,
    embeddings: Any | None = None,
) -> dict[str, Any]:
    """Run RAGAS metrics over real answers produced by the application."""
    status = ragas_status()
    if not status.available and llm is None:
        return {
            "suite": "ragas",
            "status": "blocked",
            "reason": status.reason,
            "llm_model": status.llm_model,
            "embedding_model": status.embedding_model,
            "metrics": {},
            "per_case": [],
        }

    try:
        from ragas import evaluate  # noqa: PLC0415
        from ragas.metrics import (  # noqa: PLC0415
            ContextRelevance,
            Faithfulness,
            LLMContextPrecisionWithoutReference,
            LLMContextRecall,
            ResponseRelevancy,
        )

        judge = llm or _build_llm()
        embedder = embeddings or _build_embeddings()
        dataset = _dataset_from_rows(rows)
        metrics = [
            Faithfulness(llm=judge),
            ResponseRelevancy(llm=judge, embeddings=embedder),
            LLMContextPrecisionWithoutReference(llm=judge),
            LLMContextRecall(llm=judge),
            ContextRelevance(llm=judge),
        ]
        result = evaluate(
            dataset,
            metrics=metrics,
            llm=judge,
            embeddings=embedder,
            show_progress=False,
            raise_exceptions=False,
        )
        frame = result.to_pandas()
        per_case: list[dict[str, Any]] = []
        for index, row in frame.iterrows():
            record = {"case_id": rows[index]["case_id"] if index < len(rows) else f"row-{index}"}
            for metric_name in RAGAS_METRIC_NAMES:
                if metric_name in frame.columns:
                    value = row.get(metric_name)
                    record[metric_name] = None if value != value else round(float(value), 4)
            per_case.append(record)

        aggregate: dict[str, float | None] = {}
        for metric_name in RAGAS_METRIC_NAMES:
            if metric_name in frame.columns:
                series = frame[metric_name].dropna()
                aggregate[metric_name] = round(float(series.mean()), 4) if len(series) else None

        return {
            "suite": "ragas",
            "status": "completed",
            "llm_model": status.llm_model,
            "embedding_model": status.embedding_model,
            "cases": len(rows),
            "metrics": aggregate,
            "per_case": per_case,
        }
    except Exception as error:  # noqa: BLE001 - report integration failures honestly
        return {
            "suite": "ragas",
            "status": "error",
            "reason": f"{type(error).__name__}: {error}",
            "llm_model": status.llm_model,
            "embedding_model": status.embedding_model,
            "metrics": {},
            "per_case": [],
        }
