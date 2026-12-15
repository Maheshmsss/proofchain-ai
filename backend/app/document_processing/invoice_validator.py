
def validate_invoice(invoice_data: dict) -> dict:
    """
    Validate extracted invoice fields.
    """

    errors = []
    warnings = []

    # Required fields
    required_fields = [
        "invoice_number",
        "subtotal",
        "tax",
        "total_amount"
    ]

    for field in required_fields:

        if invoice_data.get(field) is None:
            errors.append(f"Missing required field: {field}")

    # Validate invoice number
    invoice_number = invoice_data.get("invoice_number")

    if invoice_number is not None:
        if not str(invoice_number).strip():
            errors.append("Invoice number cannot be empty")

    # Validate amount values
    amount_fields = ["subtotal", "tax", "total_amount"]

    for field in amount_fields:

        value = invoice_data.get(field)

        if value is not None:

            if not isinstance(value, (int, float)):
                errors.append(f"{field} must be a number")

            elif value < 0:
                errors.append(f"{field} cannot be negative")

    # Check amount calculation
    subtotal = invoice_data.get("subtotal")
    tax = invoice_data.get("tax")
    total = invoice_data.get("total_amount")

    if all(
        isinstance(invoice_data.get(field), (int, float))
        for field in amount_fields
    ):

        expected_total = round(subtotal + tax, 2)

        if round(total, 2) != expected_total:
            errors.append(
                f"Amount mismatch: expected {expected_total}, "
                f"but extracted total is {total}"
            )

    # Final validation result
    is_valid = len(errors) == 0

    return {
        "is_valid": is_valid,
        "errors": errors,
        "warnings": warnings
    }
