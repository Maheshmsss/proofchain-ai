
from decimal import Decimal, InvalidOperation


def to_decimal(value):
    """
    Safely convert an amount into Decimal.
    """

    if value is None or isinstance(value, bool):
        return None

    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def reconcile_invoice_with_po(
    invoice_data: dict,
    po_data: dict
) -> dict:
    """
    Compare invoice information with Purchase Order information.
    """

    discrepancies = []
    matched_fields = []
    missing_fields = []

    # 1. Compare buyer
    invoice_buyer = invoice_data.get("buyer")
    po_buyer = po_data.get("buyer")

    if invoice_buyer and po_buyer:

        if invoice_buyer.strip().casefold() == po_buyer.strip().casefold():
            matched_fields.append("buyer")
        else:
            discrepancies.append({
                "field": "buyer",
                "invoice_value": invoice_buyer,
                "po_value": po_buyer,
                "message": "Buyer does not match"
            })

    else:
        missing_fields.append("buyer")

    # 2. Compare supplier
    invoice_supplier = invoice_data.get("supplier")
    po_supplier = po_data.get("supplier")

    if invoice_supplier and po_supplier:

        if invoice_supplier.strip().casefold() == po_supplier.strip().casefold():
            matched_fields.append("supplier")
        else:
            discrepancies.append({
                "field": "supplier",
                "invoice_value": invoice_supplier,
                "po_value": po_supplier,
                "message": "Supplier does not match"
            })

    else:
        missing_fields.append("supplier")

    # 3. Compare total amount
    invoice_amount = to_decimal(
        invoice_data.get("total_amount")
    )

    po_amount = to_decimal(
        po_data.get("total_amount")
    )

    if invoice_amount is not None and po_amount is not None:

        difference = invoice_amount - po_amount

        if difference == 0:
            matched_fields.append("total_amount")

        else:
            discrepancies.append({
                "field": "total_amount",
                "invoice_value": str(invoice_amount),
                "po_value": str(po_amount),
                "difference": str(difference),
                "message": (
                    "Invoice amount is higher than PO amount"
                    if difference > 0
                    else "Invoice amount is lower than PO amount"
                )
            })

    else:
        missing_fields.append("total_amount")

    # 4. Determine reconciliation status
    if discrepancies:
        status = "discrepancy_found"

    elif missing_fields:
        status = "insufficient_data"

    else:
        status = "matched"

    return {
        "status": status,
        "matched_fields": matched_fields,
        "missing_fields": missing_fields,
        "discrepancies": discrepancies
    }



def reconcile_delivery_challan_with_po(
    challan_data: dict,
    po_data: dict
) -> dict:
    """
    Compare Delivery Challan information with Purchase Order information.
    """

    discrepancies = []
    matched_fields = []
    missing_fields = []

    # 1. Compare PO number
    challan_po_number = challan_data.get("po_number")
    po_number = po_data.get("po_number")

    if challan_po_number and po_number:
        if challan_po_number.strip().casefold() == po_number.strip().casefold():
            matched_fields.append("po_number")
        else:
            discrepancies.append({
                "field": "po_number",
                "challan_value": challan_po_number,
                "po_value": po_number,
                "message": "Delivery Challan PO number does not match Purchase Order"
            })
    else:
        missing_fields.append("po_number")

    # 2. Compare buyer/customer
    challan_buyer = challan_data.get("buyer")
    po_buyer = po_data.get("buyer")

    if challan_buyer and po_buyer:
        if challan_buyer.strip().casefold() == po_buyer.strip().casefold():
            matched_fields.append("buyer")
        else:
            discrepancies.append({
                "field": "buyer",
                "challan_value": challan_buyer,
                "po_value": po_buyer,
                "message": "Delivery Challan buyer does not match PO customer"
            })
    else:
        missing_fields.append("buyer")

    # 3. Compare delivered quantity with ordered quantity
    delivered_quantity = to_decimal(
        challan_data.get("total_quantity")
    )

    ordered_quantity = to_decimal(
        po_data.get("total_quantity")
    )

    if delivered_quantity is not None and ordered_quantity is not None:
        difference = delivered_quantity - ordered_quantity

        if difference == 0:
            matched_fields.append("total_quantity")
        else:
            discrepancies.append({
                "field": "total_quantity",
                "challan_value": str(delivered_quantity),
                "po_value": str(ordered_quantity),
                "difference": str(difference),
                "message": (
                    "Delivered quantity is higher than ordered quantity"
                    if difference > 0
                    else "Delivered quantity is lower than ordered quantity"
                )
            })
    else:
        missing_fields.append("total_quantity")

    # 4. Determine reconciliation status
    if discrepancies:
        status = "discrepancy_found"
    elif missing_fields:
        status = "insufficient_data"
    else:
        status = "matched"

    return {
        "status": status,
        "matched_fields": matched_fields,
        "missing_fields": missing_fields,
        "discrepancies": discrepancies
    }
