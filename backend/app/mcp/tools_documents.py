"""Phase 6.3 — Tenant-isolated Document and Evidence MCP tools."""

from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from backend.app.mcp.auth import get_current_mcp_caller, open_mcp_db_session
from backend.app.services.core_query_service import (
    get_document_details_for_org,
    get_document_extraction_for_org,
    get_document_processing_status_for_org,
    get_evidence_graph_for_org,
    get_evidence_relationships_for_org,
    search_documents_for_org,
)


def register_document_tools(mcp: FastMCP) -> None:
    @mcp.tool(
        name="search_documents",
        description="Search organization documents by filename, description, extracted text, category, invoice_id, or purchase_order_id.",
    )
    def search_documents(
        query_text: str | None = None,
        document_category: str | None = None,
        invoice_id: int | None = None,
        purchase_order_id: int | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return search_documents_for_org(
                db,
                caller.organization_id,
                query_text=query_text,
                document_category=document_category,
                invoice_id=invoice_id,
                purchase_order_id=purchase_order_id,
                limit=limit,
                offset=offset,
            )

    @mcp.tool(
        name="get_document_details",
        description="Get document metadata, MIME type, checksum, lifecycle status, and authorized preview URL (never exposes local paths).",
    )
    def get_document_details(document_id: int) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            data = get_document_details_for_org(db, caller.organization_id, document_id)
            if data is None:
                raise ToolError("Document not found.")
            return data

    @mcp.tool(
        name="get_document_extraction",
        description="Get extracted page text, OCR methods/confidence, and structured extraction payloads for a document.",
    )
    def get_document_extraction(document_id: int) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            data = get_document_extraction_for_org(db, caller.organization_id, document_id)
            if data is None:
                raise ToolError("Document not found.")
            return data

    @mcp.tool(
        name="get_evidence_details",
        description="Get safe evidence record metadata, links, and processing info for this organization.",
    )
    def get_evidence_details(evidence_id: int) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            data = get_document_details_for_org(db, caller.organization_id, evidence_id)
            if data is None:
                raise ToolError("Evidence record not found.")
            return data

    @mcp.tool(
        name="search_evidence",
        description="Search organization evidence items by text or category without exposing internal storage paths.",
    )
    def search_evidence(
        query_text: str | None = None,
        document_category: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return search_documents_for_org(
                db,
                caller.organization_id,
                query_text=query_text,
                document_category=document_category,
                limit=limit,
                offset=offset,
            )

    @mcp.tool(
        name="get_evidence_relationships",
        description="List evidence relationships for this organization filtered by evidence_id or verification_status.",
    )
    def get_evidence_relationships(
        evidence_id: int | None = None,
        verification_status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return get_evidence_relationships_for_org(
                db,
                caller.organization_id,
                evidence_id=evidence_id,
                verification_status=verification_status,
                limit=limit,
                offset=offset,
            )

    @mcp.tool(
        name="get_evidence_graph",
        description="Retrieve the tenant-scoped evidence graph nodes/edges or connections for one evidence record.",
    )
    def get_evidence_graph(evidence_id: int | None = None) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            result = get_evidence_graph_for_org(
                db, caller.organization_id, evidence_id=evidence_id
            )
            if isinstance(result, dict) and result.get("status") == "error":
                raise ToolError(result.get("message", "Evidence record not found."))
            return result

    @mcp.tool(
        name="get_document_processing_status",
        description="Check ingestion lifecycle state, latest extraction run status, attempts, and sanitized errors for a document.",
    )
    def get_document_processing_status(document_id: int) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            data = get_document_processing_status_for_org(db, caller.organization_id, document_id)
            if data is None:
                raise ToolError("Document not found.")
            return data
