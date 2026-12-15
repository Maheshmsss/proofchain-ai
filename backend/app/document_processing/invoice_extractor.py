
import re


def extract_invoice_fields(text: str) -> dict:
    """
    Extract basic invoice fields from OCR or PDF text.
    """

    invoice_data = {
        "invoice_number": None,
        "subtotal": None,
        "tax": None,
        "total_amount": None
    }

    # Extract invoice number
    invoice_match = re.search(
        r"Invoice\s*(?:No\.?|Number|#)\s*[:.]?\s*([A-Z0-9-]+)",
        text,
        re.IGNORECASE
    )

    if invoice_match:
        invoice_data["invoice_number"] = invoice_match.group(1)

    # Extract subtotal
    subtotal_match = re.search(
        r"Subtotal\s*[:.]?\s*\$?\s*([\d,]+\.?\d*)",
        text,
        re.IGNORECASE
    )

    if subtotal_match:
        invoice_data["subtotal"] = float(
            subtotal_match.group(1).replace(",", "")
        )

    # Extract tax
    tax_match = re.search(
        r"Tax(?:\s*\([^)]*\))?\s*[:.]?\s*\$?\s*([\d,]+\.?\d*)",
        text,
        re.IGNORECASE
    )

    if tax_match:
        invoice_data["tax"] = float(
            tax_match.group(1).replace(",", "")
        )

    
    # Extract total amount
    total_match = re.search(
        r"(?im)^\s*Total\s*[:.]?\s*\$?\s*([\d,]+\.?\d*)",
        text
    )

    if total_match:
        invoice_data["total_amount"] = float(
            total_match.group(1).replace(",", "")
        )

    return invoice_data
