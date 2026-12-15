"""LangSmith tracing with conservative redaction defaults.

Tracing is disabled unless ``LANGSMITH_TRACING=true`` and an API key is set.
When enabled, the default redaction mode hides all inputs and outputs so no
document text, prompts, answers, JWTs, credentials or tenant identifiers leave
the process.  ``PROOFCHAIN_LANGSMITH_REDACTION=metadata`` keeps sanitized
metadata only and still strips content-bearing fields.
"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import logging
import os
import re
from typing import Any, Iterator

from backend.app.evaluation.config import LangSmithSettings, get_langsmith_settings

logger = logging.getLogger(__name__)

_SENSITIVE_KEY_RE = re.compile(
    r"(?i)(password|passwd|secret|token|authorization|cookie|api[_-]?key|"
    r"credential|dsn|connection[_-]?string|private[_-]?key)"
)
_CONTENT_KEY_RE = re.compile(
    r"(?i)^(text|content|document|documents|excerpt|excerpts|prompt|prompts|"
    r"answer|answers|question|questions|context|contexts|message|messages|"
    r"payload|body|input|output|inputs|outputs|file_path|extracted_text)$"
)
_EMAIL_RE = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_BEARER_RE = re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+")
_LONG_SECRET_RE = re.compile(r"\b(?:gsk_|sk-|lsv2_|ghp_)[A-Za-z0-9_\-]{8,}\b")

_CONFIGURED = False
_ACTIVE_SETTINGS: LangSmithSettings | None = None


def sanitize_text(text: str, *, max_chars: int = 512) -> str:
    """Remove common secret shapes from a string before it reaches a trace."""
    cleaned = _BEARER_RE.sub("Bearer [redacted]", text or "")
    cleaned = _JWT_RE.sub("[redacted-jwt]", cleaned)
    cleaned = _LONG_SECRET_RE.sub("[redacted-secret]", cleaned)
    cleaned = _EMAIL_RE.sub("[redacted-email]", cleaned)
    return cleaned[:max_chars]


def sanitize_trace_payload(value: Any, *, depth: int = 0) -> Any:
    """Recursively redact sensitive keys and content-bearing values."""
    if depth > 8:
        return "[redacted-depth-limit]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return sanitize_text(value)
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if _SENSITIVE_KEY_RE.search(key_text):
                result[key_text] = "[redacted]"
            elif _CONTENT_KEY_RE.match(key_text):
                result[key_text] = "[redacted-content]"
            else:
                result[key_text] = sanitize_trace_payload(item, depth=depth + 1)
        return result
    if isinstance(value, (list, tuple)):
        return [sanitize_trace_payload(item, depth=depth + 1) for item in value[:50]]
    return sanitize_text(str(value))


def hash_identifier(value: Any, *, prefix: str = "id") -> str:
    """Return a stable, non-reversible identifier for trace metadata."""
    digest = hashlib.sha256(f"proofchain-trace:{value}".encode("utf-8")).hexdigest()[:16]
    return f"{prefix}_{digest}"


def configure_langsmith_tracing(
    settings: LangSmithSettings | None = None,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Apply LangSmith environment configuration and return a safe status dict.

    The function never prints or returns the API key.  It is safe to call when
    tracing is disabled or when the client package is absent.
    """
    global _CONFIGURED, _ACTIVE_SETTINGS
    resolved = settings or get_langsmith_settings()
    _ACTIVE_SETTINGS = resolved
    status = resolved.public()

    if not resolved.enabled:
        os.environ["LANGSMITH_TRACING"] = "false"
        status["configured"] = False
        _CONFIGURED = True
        return status

    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = resolved.api_key
    os.environ["LANGSMITH_ENDPOINT"] = resolved.endpoint
    os.environ["LANGSMITH_PROJECT"] = resolved.project
    # LangChain reads the LANGCHAIN_* aliases in some versions.
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = resolved.api_key
    os.environ["LANGCHAIN_ENDPOINT"] = resolved.endpoint
    os.environ["LANGCHAIN_PROJECT"] = resolved.project

    if resolved.redaction_mode == "full" or force:
        # LangSmith's own client flags provide defence in depth even if a
        # framework emits inputs outside our wrapper.
        os.environ["LANGSMITH_HIDE_INPUTS"] = "true"
        os.environ["LANGSMITH_HIDE_OUTPUTS"] = "true"
        os.environ["LANGCHAIN_HIDE_INPUTS"] = "true"
        os.environ["LANGCHAIN_HIDE_OUTPUTS"] = "true"
    else:
        os.environ["LANGSMITH_HIDE_INPUTS"] = "false"
        os.environ["LANGSMITH_HIDE_OUTPUTS"] = "false"

    try:
        from langsmith import Client  # noqa: PLC0415

        hide = resolved.redaction_mode == "full"
        Client(
            api_url=resolved.endpoint,
            api_key=resolved.api_key,
            hide_inputs=True if hide else sanitize_trace_payload,
            hide_outputs=True if hide else sanitize_trace_payload,
            anonymizer=sanitize_trace_payload,
            timeout_ms=5000,
        )
        status["client_initialized"] = True
    except Exception as error:  # pragma: no cover - depends on environment
        logger.warning("LangSmith client initialization failed: %s", type(error).__name__)
        status["client_initialized"] = False
        status["client_error"] = type(error).__name__

    status["configured"] = True
    _CONFIGURED = True
    return status


def tracing_status() -> dict[str, Any]:
    settings = _ACTIVE_SETTINGS or get_langsmith_settings()
    status = settings.public()
    status["configured"] = _CONFIGURED
    try:
        import langsmith  # noqa: F401, PLC0415

        status["langsmith_installed"] = True
    except ImportError:
        status["langsmith_installed"] = False
    return status


def _tracing_active() -> bool:
    settings = _ACTIVE_SETTINGS
    return bool(settings and settings.enabled)


class TraceSpan:
    """Small no-op-safe span wrapper used by non-LangChain integrations."""

    def __init__(self, span: Any | None, *, full_redaction: bool):
        self._span = span
        self._full_redaction = full_redaction

    def set_outputs(self, outputs: dict[str, Any] | None) -> None:
        if self._span is None:
            return
        if self._full_redaction:
            return
        self._span.end(outputs=sanitize_trace_payload(outputs or {}))

    def set_error(self, error: BaseException | str) -> None:
        if self._span is None:
            return
        text = str(error)
        self._span.end(error=sanitize_text(text, max_chars=300))


@contextmanager
def trace_span(
    name: str,
    *,
    run_type: str = "chain",
    inputs: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    tags: list[str] | None = None,
) -> Iterator[TraceSpan]:
    """Trace one operation when tracing is enabled; otherwise yield a no-op."""
    settings = _ACTIVE_SETTINGS or get_langsmith_settings()
    full_redaction = settings.redaction_mode == "full"
    safe_inputs = {} if full_redaction else sanitize_trace_payload(inputs or {})
    safe_metadata = sanitize_trace_payload(metadata or {})
    if not _tracing_active():
        yield TraceSpan(None, full_redaction=full_redaction)
        return

    try:
        from langsmith import trace  # noqa: PLC0415

        with trace(
            name=name,
            run_type=run_type,
            inputs=safe_inputs,
            metadata=safe_metadata,
            tags=(tags or []) + ["proofchain"],
        ) as span:
            yield TraceSpan(span, full_redaction=full_redaction)
    except Exception as error:  # pragma: no cover - tracing must never break work
        logger.warning("LangSmith trace span failed: %s", type(error).__name__)
        yield TraceSpan(None, full_redaction=full_redaction)


def trace_metadata(**values: Any) -> dict[str, Any]:
    """Build sanitized metadata for agent/RAG/tool spans."""
    return sanitize_trace_payload({k: v for k, v in values.items() if v is not None})
