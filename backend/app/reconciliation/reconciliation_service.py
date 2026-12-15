
import json

from sqlalchemy.orm import Session

from backend.app.models.invoice import Invoice
from backend.app.models.purchase_order import PurchaseOrder
from backend.app.models.evidence import Evidence
from backend.app.models.customer import Customer

from backend.app.reconciliation.reconciliation_engine import (
    reconcile_invoice_with_po,
    reconcile_delivery_challan_with_po
)


def reconcile_invoice_documents(
    db: Session,
    invoice_id: int,
    organization_id: int,
) -> dict:
    """
    Retrieve the invoice and its linked purchase order
    from SQL Server, then reconcile their amounts.
    """

    invoice = (
        db.query(Invoice)
        .filter(Invoice.id == invoice_id,
                Invoice.organization_id == organization_id)
        .first()
    )

    if invoice is None:
        return {
            "status": "invoice_not_found",
            "message": "Invoice was not found."
        }

    if invoice.purchase_order_id is None:
        return {
            "status": "missing_purchase_order",
            "message": "No purchase order is linked to this invoice."
        }

    purchase_order = (
        db.query(PurchaseOrder)
        .filter(
            PurchaseOrder.id == invoice.purchase_order_id
            ,PurchaseOrder.organization_id == organization_id
        )
        .first()
    )

    if purchase_order is None:
        return {
            "status": "purchase_order_not_found",
            "message": "Linked purchase order was not found."
        }

    invoice_data = {
        "total_amount": invoice.total_amount
    }

    po_data = {
        "total_amount": purchase_order.total_amount
    }

    result = reconcile_invoice_with_po(
        invoice_data,
        po_data
    )

    return {
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "purchase_order_id": purchase_order.id,
        "po_number": purchase_order.po_number,
        "reconciliation": result
    }


def reconcile_delivery_challan_documents(
    db: Session,
    purchase_order_id: int,
    organization_id: int,
) -> dict:
    """
    Retrieve a Purchase Order and its latest linked
    Delivery Challan evidence, then reconcile them.
    """

    # 1. Find the Purchase Order
    purchase_order = (
        db.query(PurchaseOrder)
        .filter(PurchaseOrder.id == purchase_order_id,
                PurchaseOrder.organization_id == organization_id)
        .first()
    )

    if purchase_order is None:
        return {
            "status": "purchase_order_not_found",
            "message": "Purchase Order was not found."
        }

    # 2. Find the customer linked to the PO
    customer = (
        db.query(Customer)
        .filter(Customer.id == purchase_order.customer_id,
                Customer.organization_id == organization_id)
        .first()
    )

    if customer is None:
        return {
            "status": "customer_not_found",
            "message": "Customer linked to the Purchase Order was not found."
        }

    # 3. Find the latest linked Delivery Challan
    evidence = (
        db.query(Evidence)
        .filter(
            Evidence.purchase_order_id == purchase_order.id,
            Evidence.document_category == "delivery_challan"
            ,Evidence.organization_id == organization_id
        )
        .order_by(Evidence.uploaded_at.desc())
        .first()
    )

    if evidence is None:
        return {
            "status": "missing_delivery_challan",
            "message": "No Delivery Challan is linked to this Purchase Order."
        }

    # 4. Read extracted Delivery Challan data
    if not evidence.extracted_data:
        return {
            "status": "missing_extracted_data",
            "message": "Delivery Challan has not been extracted yet.",
            "evidence_id": evidence.id
        }

    try:
        challan_data = json.loads(evidence.extracted_data)
    except (json.JSONDecodeError, TypeError):
        return {
            "status": "invalid_extracted_data",
            "message": "Delivery Challan extracted data is not valid JSON.",
            "evidence_id": evidence.id
        }

    if not isinstance(challan_data, dict):
        return {
            "status": "invalid_extracted_data",
            "message": "Delivery Challan extracted data must be a JSON object.",
            "evidence_id": evidence.id
        }

    # 5. Prepare Purchase Order data
    po_data = {
        "po_number": purchase_order.po_number,
        "buyer": customer.company_name,
        "total_quantity": purchase_order.total_quantity
    }

    # 6. Reconcile Delivery Challan with Purchase Order
    result = reconcile_delivery_challan_with_po(
        challan_data,
        po_data
    )

    # 7. Return reconciliation report
    return {
        "purchase_order_id": purchase_order.id,
        "po_number": purchase_order.po_number,
        "evidence_id": evidence.id,
        "document_name": evidence.document_name,
        "challan_data": challan_data,
        "reconciliation": result
    }
