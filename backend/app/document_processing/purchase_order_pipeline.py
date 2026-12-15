
from backend.app.document_processing.purchase_order_extractor import (
    extract_purchase_order_fields
)

from backend.app.document_processing.purchase_order_validator import (
    validate_purchase_order
)


def process_purchase_order_text(text: str) -> dict:
    """
    Extract and validate Purchase Order information.
    """

    # Step 1: Extract structured PO information
    po_data = extract_purchase_order_fields(text)

    # Step 2: Validate extracted information
    validation_result = validate_purchase_order(po_data)

    # Step 3: Return complete result
    return {
        "po_data": po_data,
        "validation": validation_result
    }
