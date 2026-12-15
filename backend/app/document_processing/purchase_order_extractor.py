
import re


def extract_purchase_order_fields(text: str) -> dict:

    po_data = {
        "po_number": None,
        "buyer": None,
        "supplier": None,
        "po_date": None,
        "total_amount": None
    }

    # 1. Extract PO number
    po_match = re.search(
        r"(?:PO|Purchase Order)\s*(?:No\.?|Number|#)\s*[:.]?\s*([A-Z0-9/-]+)",
        text,
        re.IGNORECASE
    )

    if po_match:
        po_data["po_number"] = po_match.group(1)

    # 2. Extract buyer

    # First, try an explicitly labelled Buyer field
    buyer_match = re.search(
        r"Buyer\s*[:.]?\s*([^\n]+)",
        text,
        re.IGNORECASE
    )

    if buyer_match:
        po_data["buyer"] = buyer_match.group(1).strip()

    else:
        # Otherwise, use the first company line after PURCHASE ORDER
        buyer_match = re.search(
            r"PURCHASE ORDER\s*\n+\s*([^\n]+)",
            text,
            re.IGNORECASE
        )

        if buyer_match:
            buyer_candidate = buyer_match.group(1).strip()

            # Avoid treating a PO number as the buyer
            if not re.match(
                r"PO\s*(?:NO\.?|NUMBER|#)",
                buyer_candidate,
                re.IGNORECASE
            ):
                po_data["buyer"] = buyer_candidate
                
    # 3. Extract supplier
    supplier_match = re.search(
        r"Supplier\s*[:.]?\s*\n?\s*([^\n]+)",
        text,
        re.IGNORECASE
    )

    if supplier_match:
        po_data["supplier"] = supplier_match.group(1).strip()

    # 4. Extract PO date
    date_match = re.search(
        r"(?:PO Date|Purchase Order Date|Date)\s*[:.]?\s*"
        r"(\d{1,2}[-/]\d{1,2}[-/]\d{4}|"
        r"[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})",
        text,
        re.IGNORECASE
    )

    if date_match:
        po_data["po_date"] = date_match.group(1).strip()

    # 5. Extract total amount
    total_match = re.search(
        r"(?im)^\s*(?:Grand Total|Total Amount|Total)\s*"
        r"[:.]?\s*(?:₹|\$)?\s*([\d,]+\.?\d*)",
        text
    )

    if total_match:
        po_data["total_amount"] = float(
            total_match.group(1).replace(",", "")
        )

    return po_data
