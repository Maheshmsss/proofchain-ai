"""Phase 6.2 — Read-only tenant-isolated SQL Server / ORM MCP tools."""

from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

from backend.app.mcp.auth import get_current_mcp_caller, open_mcp_db_session
from backend.app.services.core_query_service import (
    get_customer_details_for_org,
    get_delivery_details_for_org,
    get_evidence_summary_for_org,
    get_financial_summary_for_org,
    get_invoice_details_for_org,
    get_payment_details_for_org,
    get_purchase_order_details_for_org,
    list_customers_for_org,
    list_deliveries_for_org,
    list_invoices_for_org,
    list_payments_for_org,
    list_purchase_orders_for_org,
)


def register_database_tools(mcp: FastMCP) -> None:
    @mcp.tool(
        name="list_customers",
        description="List customers belonging to the authenticated organization with optional search and pagination.",
    )
    def list_customers(
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return list_customers_for_org(
                db, caller.organization_id, search=search, limit=limit, offset=offset
            )

    @mcp.tool(
        name="get_customer_details",
        description="Get detailed customer profile plus related invoices and purchase orders for this organization.",
    )
    def get_customer_details(customer_id: int) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            data = get_customer_details_for_org(db, caller.organization_id, customer_id)
            if data is None:
                raise ToolError("Customer not found.")
            return data

    @mcp.tool(
        name="list_invoices",
        description="List organization invoices with optional status, unpaid_only, customer_id, or invoice_number filter.",
    )
    def list_invoices(
        status: str | None = None,
        customer_id: int | None = None,
        invoice_number: str | None = None,
        unpaid_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return list_invoices_for_org(
                db,
                caller.organization_id,
                status=status,
                customer_id=customer_id,
                invoice_number=invoice_number,
                unpaid_only=unpaid_only,
                limit=limit,
                offset=offset,
            )

    @mcp.tool(
        name="get_invoice_details",
        description="Get invoice details including customer, linked purchase order, payments, and evidence metadata.",
    )
    def get_invoice_details(
        invoice_id: int | None = None,
        invoice_number: str | None = None,
    ) -> dict[str, Any]:
        if invoice_id is None and not (invoice_number and invoice_number.strip()):
            raise ToolError("Provide invoice_id or invoice_number.")
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            data = get_invoice_details_for_org(
                db,
                caller.organization_id,
                invoice_id=invoice_id,
                invoice_number=invoice_number,
            )
            if data is None:
                raise ToolError("Invoice not found.")
            return data

    @mcp.tool(
        name="list_purchase_orders",
        description="List organization purchase orders with optional status, customer_id, or po_number filter.",
    )
    def list_purchase_orders(
        status: str | None = None,
        customer_id: int | None = None,
        po_number: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return list_purchase_orders_for_org(
                db,
                caller.organization_id,
                status=status,
                customer_id=customer_id,
                po_number=po_number,
                limit=limit,
                offset=offset,
            )

    @mcp.tool(
        name="get_purchase_order_details",
        description="Get purchase order details including linked invoices, deliveries, and evidence metadata.",
    )
    def get_purchase_order_details(
        purchase_order_id: int | None = None,
        po_number: str | None = None,
    ) -> dict[str, Any]:
        if purchase_order_id is None and not (po_number and po_number.strip()):
            raise ToolError("Provide purchase_order_id or po_number.")
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            data = get_purchase_order_details_for_org(
                db,
                caller.organization_id,
                purchase_order_id=purchase_order_id,
                po_number=po_number,
            )
            if data is None:
                raise ToolError("Purchase order not found.")
            return data

    @mcp.tool(
        name="list_payments",
        description="List organization payments with optional invoice_id or payment_reference filter.",
    )
    def list_payments(
        invoice_id: int | None = None,
        payment_reference: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return list_payments_for_org(
                db,
                caller.organization_id,
                invoice_id=invoice_id,
                payment_reference=payment_reference,
                limit=limit,
                offset=offset,
            )

    @mcp.tool(
        name="get_payment_details",
        description="Get payment details and linked invoice information for this organization.",
    )
    def get_payment_details(payment_id: int) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            data = get_payment_details_for_org(db, caller.organization_id, payment_id)
            if data is None:
                raise ToolError("Payment not found.")
            return data

    @mcp.tool(
        name="list_deliveries",
        description="List organization deliveries with optional purchase_order_id, customer_id, or delivery_number filter.",
    )
    def list_deliveries(
        purchase_order_id: int | None = None,
        customer_id: int | None = None,
        delivery_number: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return list_deliveries_for_org(
                db,
                caller.organization_id,
                purchase_order_id=purchase_order_id,
                customer_id=customer_id,
                delivery_number=delivery_number,
                limit=limit,
                offset=offset,
            )

    @mcp.tool(
        name="get_delivery_details",
        description="Get delivery details and linked purchase order for this organization.",
    )
    def get_delivery_details(delivery_id: int) -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            data = get_delivery_details_for_org(db, caller.organization_id, delivery_id)
            if data is None:
                raise ToolError("Delivery not found.")
            return data

    @mcp.tool(
        name="get_financial_summary",
        description="Get financial totals, received payments, outstanding balances, and overdue invoice counts.",
    )
    def get_financial_summary() -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return get_financial_summary_for_org(db, caller.organization_id)

    @mcp.tool(
        name="get_evidence_summary",
        description="Get organization-level evidence counts, categories, processing states, and relationship counts.",
    )
    def get_evidence_summary() -> dict[str, Any]:
        caller = get_current_mcp_caller()
        with open_mcp_db_session() as db:
            return get_evidence_summary_for_org(db, caller.organization_id)
