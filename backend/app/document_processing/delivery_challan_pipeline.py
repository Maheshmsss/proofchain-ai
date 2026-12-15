
from backend.app.document_processing.delivery_challan_extractor import (
    extract_delivery_challan_data
)

from backend.app.document_processing.delivery_challan_validator import (
    validate_delivery_challan_data
)


def process_delivery_challan_text(text: str) -> dict:
    """
    Complete Delivery Challan processing pipeline.
    """

    # Step 1: Extract information
    challan_data = extract_delivery_challan_data(text)

    # Step 2: Validate extracted information
    validation_result = validate_delivery_challan_data(
        challan_data
    )

    # Step 3: Return complete result
    return {
        "challan_data": challan_data,
        "validation": validation_result
    }
