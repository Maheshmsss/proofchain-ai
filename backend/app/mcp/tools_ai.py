"""Phase 6.5 — AI Intelligence MCP tools reusing Phase 5 services."""

from typing import Any

from fastapi import HTTPException
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from backend.app.evaluation.ai_evaluation_service import (
    list_evaluation_runs,
    run_and_store_evaluation,
)
from backend.app.mcp.auth import ANALYST_AND_ABOVE, authorize_mcp_role, get_current_mcp_caller, open_mcp_db_session
from backend.app.models.invoice import Invoice
from backend.app.models.phase5 import StructuredExtraction
from backend.app.reconciliation.missing_proof_service import detect_missing_proof_for_purchase_order
from backend.app.services.ai_summary_service import (
    generate_invoice_evidence_or_investigation_summary,
    list_summaries,
    serialize_summary,
)
from backend.app.services.anomaly_detection_service import (
    list_anomalies,
    run_anomaly_scan,
    serialize_anomaly,
)
from backend.app.services.document_ingestion_service import has_table
from backend.app.services.evidence_matching_service import generate_intelligent_suggestions
from backend.app.services.phase5_structured_extraction import (
    extract_structured_for_document,
    serialize_structured_extraction,
)


def register_ai_tools(mcp: FastMCP) -> None:
    @mcp.tool(
        name="generate_evidence_summary",
        description="Generate a citation-grounded evidence or investigation summary for an invoice (never modifies core business records).",
    )
    def generate_evidence_summary(
        invoice_id: int,
        summary_type: str = "evidence",
        confirm_overwrite: bool = False,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        normalized = summary_type.strip().lower()
        if normalized not in {"evidence", "investigation"}:
            raise ToolError("summary_type must be 'evidence' or 'investigation'.")
        with open_mcp_db_session() as db:
            try:
                return generate_invoice_evidence_or_investigation_summary(
                    db=db,
                    invoice_id=invoice_id,
                    organization_id=caller.organization_id,
                    actor_email=caller.email,
                    summary_type=normalized,
                    confirm_overwrite=confirm_overwrite,
                )
            except HTTPException as err:
                raise ToolError(str(err.detail)) from err

    @mcp.tool(
        name="get_ai_findings",
        description="List saved AI summaries and grounded findings for the authenticated organization.",
    )
    def get_ai_findings(
        document_id: int | None = None,
        summary_type: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        lim = max(1, min(100, int(limit)))
        with open_mcp_db_session() as db:
            rows = list_summaries(
                db=db,
                organization_id=caller.organization_id,
                summary_type=summary_type,
            )
            if document_id is not None:
                rows = [r for r in rows if r.get("document_id") == document_id]
            items = rows[:lim]
            return {
                "organization_id": caller.organization_id,
                "total": len(items),
                "items": items,
            }

    @mcp.tool(
        name="get_anomaly_detection_results",
        description="List deterministic and AI-assisted anomaly findings for the organization, optionally running a fresh scan (analyst+).",
    )
    def get_anomaly_detection_results(
        status: str | None = None,
        severity: str | None = None,
        run_scan: bool = False,
        limit: int = 100,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        if run_scan:
            try:
                authorize_mcp_role(caller, ANALYST_AND_ABOVE, "get_anomaly_detection_results(run_scan=True)")
            except PermissionError as err:
                raise ToolError(str(err)) from err
        lim = max(1, min(200, int(limit)))
        with open_mcp_db_session() as db:
            created_count = None
            if run_scan:
                scan_res = run_anomaly_scan(
                    db=db,
                    organization_id=caller.organization_id,
                    actor_email=caller.email,
                    include_evidence_checks=True,
                )
                created_count = scan_res.get("created")
            rows = list_anomalies(
                db=db,
                organization_id=caller.organization_id,
                status=status,
                severity=severity,
            )
            items = rows[:lim]
            return {
                "organization_id": caller.organization_id,
                "scan_executed": bool(run_scan),
                "newly_created": created_count,
                "total": len(items),
                "items": items,
            }

    @mcp.tool(
        name="get_evidence_intelligence",
        description="Compute deterministic + explainable relationship suggestions and missing-proof analysis for an organization or invoice.",
    )
    def get_evidence_intelligence(invoice_id: int | None = None) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            suggestions = generate_intelligent_suggestions(
                db=db, organization_id=caller.organization_id
            )
            missing_proof = None
            if invoice_id is not None:
                inv = (
                    db.query(Invoice)
                    .filter(
                        Invoice.id == invoice_id,
                        Invoice.organization_id == caller.organization_id,
                    )
                    .first()
                )
                if inv is None:
                    raise ToolError("Invoice not found.")
                if inv.purchase_order_id is not None:
                    missing_proof = detect_missing_proof_for_purchase_order(
                        db=db,
                        purchase_order_id=inv.purchase_order_id,
                        organization_id=caller.organization_id,
                    )
            return {
                "organization_id": caller.organization_id,
                "invoice_id": invoice_id,
                "missing_proof": missing_proof,
                **suggestions,
            }

    @mcp.tool(
        name="get_extraction_results",
        description="Retrieve structured extraction results for a document, optionally triggering extraction (analyst+; never mutates business records).",
    )
    def get_extraction_results(
        document_id: int,
        run_extraction: bool = False,
        document_type: str = "auto",
        use_llm: bool = True,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        if run_extraction:
            try:
                authorize_mcp_role(caller, ANALYST_AND_ABOVE, "get_extraction_results(run_extraction=True)")
            except PermissionError as err:
                raise ToolError(str(err)) from err
        with open_mcp_db_session() as db:
            try:
                if run_extraction:
                    extracted = extract_structured_for_document(
                        db=db,
                        document_id=document_id,
                        organization_id=caller.organization_id,
                        actor_email=caller.email,
                        requested_type=document_type,
                        use_llm=use_llm,
                    )
                    return {
                        "organization_id": caller.organization_id,
                        "document_id": document_id,
                        "items": [extracted],
                    }
                if not has_table(db, "structured_extractions"):
                    return {"organization_id": caller.organization_id, "document_id": document_id, "items": []}
                rows = (
                    db.query(StructuredExtraction)
                    .filter(
                        StructuredExtraction.document_id == document_id,
                        StructuredExtraction.organization_id == caller.organization_id,
                    )
                    .order_by(StructuredExtraction.id.desc())
                    .all()
                )
                return {
                    "organization_id": caller.organization_id,
                    "document_id": document_id,
                    "items": [serialize_structured_extraction(r) for r in rows],
                }
            except HTTPException as err:
                raise ToolError(str(err.detail)) from err

    @mcp.tool(
        name="get_ai_evaluation_results",
        description="Admin/Owner only: list AI evaluation runs or execute offline evaluation benchmark.",
    )
    def get_ai_evaluation_results(run_offline: bool = False, top_k: int = 3) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            latest_run = None
            if run_offline:
                latest_run = run_and_store_evaluation(
                    db=db,
                    organization_id=caller.organization_id,
                    actor_email=caller.email,
                    top_k=max(1, min(10, int(top_k))),
                )
            runs = list_evaluation_runs(db=db, organization_id=caller.organization_id)
            return {
                "organization_id": caller.organization_id,
                "executed": bool(run_offline),
                "latest_run": latest_run,
                "runs": runs,
            }
