
from datetime import datetime


def validate_purchase_order(po_data: dict) -> dict:

    errors = []
    warnings = []

    # 1. Check required fields
    required_fields = [
        "po_number",
        "buyer",
        "supplier",
        "po_date",
        "total_amount"
    ]

    for field in required_fields:
        value = po_data.get(field)

        if value is None or (
            isinstance(value, str) and not value.strip()
        ):
            errors.append(f"Missing required field: {field}")

    # 2. Validate PO date
    po_date = po_data.get("po_date")

    if po_date:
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
                datetime.strptime(po_date.strip(), date_format)
                valid_date = True
                break
            except ValueError:
                continue

        if not valid_date:
            errors.append("Invalid PO date format")

    # 3. Validate total amount
    total_amount = po_data.get("total_amount")

    if total_amount is not None:

        if (
            isinstance(total_amount, bool)
            or not isinstance(total_amount, (int, float))
        ):
            errors.append("Total amount must be a number")

        elif total_amount <= 0:
            errors.append("Total amount must be greater than zero")

    return {
        "is_valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings
    }
