
from datetime import datetime


def validate_delivery_challan_data(data: dict) -> dict:
    """
    Validate extracted Delivery Challan information.
    """

    errors = []
    warnings = []

    # Required fields
    required_fields = [
        "challan_number",
        "po_number",
        "delivery_date",
        "buyer",
        "supplier"
    ]

    # Check missing fields
    for field in required_fields:
        if not data.get(field):
            errors.append(f"Missing required field: {field}")

    # Validate delivery date
    delivery_date = data.get("delivery_date")

    if delivery_date:
        date_formats = [
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%Y-%m-%d",
            "%b %d, %Y",
            "%B %d, %Y",
            "%b %d %Y",
            "%B %d %Y"
        ]

        valid_date = False

        for date_format in date_formats:
            try:
                datetime.strptime(
                    delivery_date.strip(),
                    date_format
                )
                valid_date = True
                break
            except ValueError:
                continue

        if not valid_date:
            errors.append("Invalid delivery date format")

    # Validate quantity
    quantity = data.get("total_quantity")

    if quantity is not None and quantity <= 0:
        errors.append("Total quantity must be greater than zero")

    # Check receiver information
    if not data.get("received_by"):
        warnings.append("Receiver information is missing")

    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings
    }
