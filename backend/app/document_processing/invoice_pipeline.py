
from backend.app.document_processing.invoice_extractor import (
    extract_invoice_fields
)

from backend.app.document_processing.invoice_validator import (
    validate_invoice
)


def process_invoice_text(text: str) -> dict:
    """
    Extract and validate invoice information.
    """

    # Step 1: Extract invoice fields
    invoice_data = extract_invoice_fields(text)

    # Step 2: Validate extracted fields
    validation_result = validate_invoice(invoice_data)

    # Step 3: Combine both results
    return {
        "invoice_data": invoice_data,
        "validation": validation_result
    }
