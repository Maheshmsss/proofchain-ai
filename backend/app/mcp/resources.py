"""Phase 6.9 — Authenticated, tenant-isolated MCP resources."""

import json

from fastmcp import FastMCP

from backend.app.mcp.auth import get_current_mcp_caller, open_mcp_db_session
from backend.app.services.anomaly_detection_service import list_anomalies, serialize_anomaly
from backend.app.services.core_query_service import (
    list_customers_for_org,
    list_invoices_for_org,
    list_purchase_orders_for_org,
    search_documents_for_org,
)


def register_mcp_resources(mcp: FastMCP) -> None:
    @mcp.resource(
        "proofchain://customers",
        name="organization_customers",
        description="Authenticated tenant's customers list (up to 50 records).",
        mime_type="application/json",
    )
    def customers_resource() -> str:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return json.dumps(list_customers_for_org(db, caller.organization_id, limit=50), default=str)

    @mcp.resource(
        "proofchain://invoices",
        name="organization_invoices",
        description="Authenticated tenant's invoices with paid and outstanding balances.",
        mime_type="application/json",
    )
    def invoices_resource() -> str:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return json.dumps(list_invoices_for_org(db, caller.organization_id, limit=50), default=str)

    @mcp.resource(
        "proofchain://purchase-orders",
        name="organization_purchase_orders",
        description="Authenticated tenant's purchase orders.",
        mime_type="application/json",
    )
    def purchase_orders_resource() -> str:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return json.dumps(
                list_purchase_orders_for_org(db, caller.organization_id, limit=50), default=str
            )

    @mcp.resource(
        "proofchain://evidence",
        name="organization_evidence",
        description="Authenticated tenant's evidence records (without internal storage paths).",
        mime_type="application/json",
    )
    def evidence_resource() -> str:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return json.dumps(search_documents_for_org(db, caller.organization_id, limit=50), default=str)

    @mcp.resource(
        "proofchain://documents",
        name="organization_documents",
        description="Authenticated tenant's uploaded documents and preview metadata.",
        mime_type="application/json",
    )
    def documents_resource() -> str:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return json.dumps(search_documents_for_org(db, caller.organization_id, limit=50), default=str)

    @mcp.resource(
        "proofchain://anomalies",
        name="organization_anomalies",
        description="Authenticated tenant's detected anomaly findings.",
        mime_type="application/json",
    )
    def anomalies_resource() -> str:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            rows = list_anomalies(db=db, organization_id=caller.organization_id)
            payload = {
                "organization_id": caller.organization_id,
                "total": len(rows),
                "items": rows[:100],
            }
            return json.dumps(payload, default=str)
