"""Configuration helpers for the unified AI evaluation framework.

Every external integration is opt-in.  Importing this module never enables
LangSmith tracing and never reads or prints secret values.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Any

from backend.app.core.config import BASE_DIR, get_embedding_model, get_groq_model

_TRUE_VALUES = {"1", "true", "yes", "on"}


def _truthy(raw: str | None) -> bool:
    return (raw or "").strip().lower() in _TRUE_VALUES


def _base_dir() -> Path:
    return Path(os.getenv("PROOFCHAIN_AI_EVAL_DIR", str(BASE_DIR / "reports" / "ai-evaluation")))


@dataclass(frozen=True)
class LangSmithSettings:
    """Resolved LangSmith settings.  The API key is never rendered by ``repr``."""

    requested: bool
    enabled: bool
    project: str
    endpoint: str
    api_key_present: bool
    redaction_mode: str
    reason: str
    api_key: str = field(default="", repr=False, compare=False)

    def public(self) -> dict[str, Any]:
        return {
            "requested": self.requested,
            "enabled": self.enabled,
            "project": self.project,
            "endpoint": self.endpoint,
            "api_key_present": self.api_key_present,
            "redaction_mode": self.redaction_mode,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class EvaluationSettings:
    run_id: str
    started_at: str
    output_dir: Path
    dataset_path: Path
    top_k: int
    embedding_model: str
    groq_model: str
    groq_configured: bool
    langsmith: LangSmithSettings
    ragas_requested: bool
    deepeval_requested: bool
    include_real_ocr: bool
    api_url: str | None

    def public(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "started_at": self.started_at,
            "output_dir": str(self.output_dir),
            "dataset_path": str(self.dataset_path),
            "top_k": self.top_k,
            "embedding_model": self.embedding_model,
            "groq_model": self.groq_model,
            "groq_configured": self.groq_configured,
            "langsmith": self.langsmith.public(),
            "ragas_requested": self.ragas_requested,
            "deepeval_requested": self.deepeval_requested,
            "include_real_ocr": self.include_real_ocr,
            "api_url": self.api_url,
        }


def get_langsmith_settings() -> LangSmithSettings:
    requested = _truthy(os.getenv("LANGSMITH_TRACING"))
    api_key = os.getenv("LANGSMITH_API_KEY", "").strip()
    project = os.getenv("LANGSMITH_PROJECT", "ProofChain-AI").strip() or "ProofChain-AI"
    endpoint = (
        os.getenv("LANGSMITH_ENDPOINT", "https://api.smith.langchain.com").strip()
        or "https://api.smith.langchain.com"
    )
    redaction_mode = os.getenv("PROOFCHAIN_LANGSMITH_REDACTION", "full").strip().lower()
    if redaction_mode not in {"full", "metadata"}:
        redaction_mode = "full"

    if not requested:
        return LangSmithSettings(
            requested=False,
            enabled=False,
            project=project,
            endpoint=endpoint,
            api_key_present=bool(api_key),
            redaction_mode=redaction_mode,
            reason="LANGSMITH_TRACING is not enabled",
            api_key=api_key,
        )
    if not api_key:
        return LangSmithSettings(
            requested=True,
            enabled=False,
            project=project,
            endpoint=endpoint,
            api_key_present=False,
            redaction_mode=redaction_mode,
            reason="LANGSMITH_API_KEY is missing",
            api_key=api_key,
        )
    return LangSmithSettings(
        requested=True,
        enabled=True,
        project=project,
        endpoint=endpoint,
        api_key_present=True,
        redaction_mode=redaction_mode,
        reason="tracing enabled by environment",
        api_key=api_key,
    )


def get_evaluation_settings(
    *,
    dataset_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    top_k: int | None = None,
    include_real_ocr: bool | None = None,
    api_url: str | None = None,
    run_id: str | None = None,
) -> EvaluationSettings:
    now = datetime.now(timezone.utc)
    default_dataset = Path(__file__).resolve().parent / "proofchain_eval_dataset.json"
    resolved_dataset = Path(dataset_path).resolve() if dataset_path else default_dataset
    resolved_output = Path(output_dir).resolve() if output_dir else _base_dir()
    resolved_run_id = run_id or f"eval-{now.strftime('%Y%m%dT%H%M%SZ')}"
    return EvaluationSettings(
        run_id=resolved_run_id,
        started_at=now.isoformat(),
        output_dir=resolved_output,
        dataset_path=resolved_dataset,
        top_k=int(top_k if top_k is not None else os.getenv("PROOFCHAIN_EVAL_TOP_K", "3")),
        embedding_model=get_embedding_model(),
        groq_model=get_groq_model(),
        groq_configured=bool(os.getenv("GROQ_API_KEY", "").strip()),
        langsmith=get_langsmith_settings(),
        ragas_requested=_truthy(os.getenv("PROOFCHAIN_EVAL_RAGAS", "true")),
        deepeval_requested=_truthy(os.getenv("PROOFCHAIN_EVAL_DEEPEVAL", "true")),
        include_real_ocr=(
            include_real_ocr
            if include_real_ocr is not None
            else _truthy(os.getenv("PROOFCHAIN_EVAL_REAL_OCR", "false"))
        ),
        api_url=(api_url or os.getenv("PROOFCHAIN_EVAL_API_URL") or "").strip() or None,
    )
