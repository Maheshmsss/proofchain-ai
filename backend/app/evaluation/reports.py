"""JSON and Markdown report rendering for AI evaluation runs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _fmt(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def _metric_table(metrics: dict[str, Any]) -> list[str]:
    if not metrics:
        return ["_No metric values were produced._"]
    lines = ["| Metric | Value |", "| --- | --- |"]
    for name, value in metrics.items():
        if isinstance(value, (dict, list)):
            continue
        lines.append(f"| `{name}` | {_fmt(value)} |")
    return lines


def write_json_report(result: dict[str, Any], output_dir: str | Path) -> Path:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{result['run_id']}.json"
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return path


def render_markdown(result: dict[str, Any]) -> str:
    lines = [
        f"# ProofChain AI Evaluation Run `{result['run_id']}`",
        "",
        f"- Started: `{result.get('started_at')}`",
        f"- Finished: `{result.get('finished_at')}`",
        f"- Embedding model: `{result.get('config', {}).get('embedding_model')}`",
        f"- Groq model: `{result.get('config', {}).get('groq_model')}`",
        f"- Groq configured: `{result.get('config', {}).get('groq_configured')}`",
        "",
        "## Suite status",
        "",
        "| Suite | Status | Reason |",
        "| --- | --- | --- |",
    ]
    for name, suite in (result.get("suites") or {}).items():
        lines.append(f"| {name} | {suite.get('status')} | {suite.get('reason') or ''} |")

    offline = result.get("suites", {}).get("offline", {})
    if offline.get("status") == "completed":
        lines += ["", "## Offline deterministic metrics", ""]
        lines += _metric_table(offline.get("metrics", {}))

    rag = result.get("suites", {}).get("rag", {})
    if rag:
        lines += ["", "## RAG answer and citation metrics", ""]
        lines += _metric_table(rag.get("metrics", {}))
        lines += [
            "",
            "| Case | Grounded | Expected answer | Citation recall | Citation precision | Term grounding | Latency (ms) |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for row in rag.get("per_case", []):
            lines.append(
                f"| {row['case_id']} | {row.get('grounded')} | {row.get('should_answer')} | "
                f"{_fmt(row.get('citation_recall'))} | {_fmt(row.get('citation_precision'))} | "
                f"{_fmt(row.get('term_score'))} | {_fmt(row.get('latency_ms'))} |"
            )

    ragas = result.get("suites", {}).get("ragas", {})
    if ragas:
        lines += ["", "## RAGAS", "", f"Status: **{ragas.get('status')}**"]
        if ragas.get("reason"):
            lines += ["", f"Reason: {ragas['reason']}"]
        if ragas.get("metrics"):
            lines += [""] + _metric_table(ragas["metrics"])

    deepeval = result.get("suites", {}).get("deepeval", {})
    if deepeval:
        lines += ["", "## DeepEval", "", f"Status: **{deepeval.get('status')}**"]
        if deepeval.get("reason"):
            lines += ["", f"Reason: {deepeval['reason']}"]
        if deepeval.get("metrics"):
            lines += [""] + _metric_table(deepeval["metrics"])

    safety = result.get("suites", {}).get("safety", {})
    if safety:
        lines += ["", "## Deterministic safety gate", "", f"Status: **{safety.get('status')}**", ""]
        lines += ["| Check | Result | Critical | Detail |", "| --- | --- | --- | --- |"]
        for check in safety.get("checks", []):
            lines.append(
                f"| {check['name']} | {check['result']} | {bool(check.get('critical'))} | "
                f"{check.get('detail', '')} |"
            )
        lines += ["", f"Critical failures: `{safety.get('critical_failures', 0)}`"]

    lines += ["", "## Configuration", "", "```json", json.dumps(result.get("config", {}), indent=2), "```"]
    if result.get("known_limitations"):
        lines += ["", "## Known limitations", ""]
        lines += [f"- {item}" for item in result["known_limitations"]]
    lines.append("")
    return "\n".join(lines)


def write_markdown_report(result: dict[str, Any], output_dir: str | Path) -> Path:
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{result['run_id']}.md"
    path.write_text(render_markdown(result), encoding="utf-8")
    return path


def write_reports(result: dict[str, Any], output_dir: str | Path) -> tuple[Path, Path]:
    return write_json_report(result, output_dir), write_markdown_report(result, output_dir)
