
import re


def extract_delivery_challan_data(text: str) -> dict:
    """
    Extract important information from Delivery Challan text.
    """

    if not text or not text.strip():
        raise ValueError("Delivery Challan text is empty")

    # Normalize text
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n+", "\n", text)

    def find_value(pattern):
        match = re.search(
            pattern,
            text,
            re.IGNORECASE | re.MULTILINE
        )

        return match.group(1).strip() if match else None

    # Delivery Challan Number
    challan_number = find_value(
        r"^[ \t]*(?:delivery[ \t]+challan|challan)"
        r"[ \t]+(?:no\.?|number)"
        r"[ \t]*[:#-]?[ \t]*(?:\n[ \t]*)?"
        r"([A-Z0-9][A-Z0-9/-]*)[ \t]*$"
    )

    # Purchase Order Number
    po_number = find_value(
        r"(?:purchase\s+order\s*(?:no|number)?|po\s*(?:no|number))"
        r"\s*[:#-]?\s*([A-Z0-9/-]+)"
    )

    # Delivery Date
    delivery_date = find_value(
        r"(?:delivery\s+date|date\s+of\s+delivery)"
        r"\s*[:#-]?\s*([A-Za-z0-9, /.-]+)"
    )

    # Buyer / Customer
    buyer = find_value(
        r"(?:buyer|customer|delivered\s+to)"
        r"\s*[:#-]?\s*([^\n]+)"
    )

    # Supplier
    supplier = find_value(
        r"(?:supplier|vendor|delivered\s+by)"
        r"\s*[:#-]?\s*([^\n]+)"
    )

    # Receiver name
    received_by = find_value(
        r"(?:received\s+by|receiver\s+name)"
        r"\s*[:#-]?\s*([^\n]+)"
    )

    # Total quantity, when explicitly mentioned
    total_quantity = find_value(
        r"(?:total\s+quantity|total\s+qty)"
        r"\s*[:#-]?\s*([0-9,.]+)"
    )

    if total_quantity:
        total_quantity = float(
            total_quantity.replace(",", "")
        )

    return {
        "challan_number": challan_number,
        "po_number": po_number,
        "buyer": buyer,
        "supplier": supplier,
        "delivery_date": delivery_date,
        "total_quantity": total_quantity,
        "received_by": received_by
    }
