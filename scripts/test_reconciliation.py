
from backend.app.reconciliation.reconciliation_engine import (
    reconcile_invoice_with_po
)


# TEST 1: Invoice and PO match
invoice_data = {
    "buyer": "XYZ Company",
    "supplier": "ABC Furniture",
    "total_amount": 200000
}

po_data = {
    "buyer": "XYZ Company",
    "supplier": "ABC Furniture",
    "total_amount": 200000
}

print("\nTEST 1: MATCHING DOCUMENTS")

result = reconcile_invoice_with_po(invoice_data, po_data)
print(result)


# TEST 2: Amount mismatch
invoice_data = {
    "buyer": "XYZ Company",
    "supplier": "ABC Furniture",
    "total_amount": 220000
}

po_data = {
    "buyer": "XYZ Company",
    "supplier": "ABC Furniture",
    "total_amount": 200000
}

print("\nTEST 2: AMOUNT MISMATCH")

result = reconcile_invoice_with_po(invoice_data, po_data)
print(result)


# TEST 3: Missing information
invoice_data = {
    "buyer": "XYZ Company",
    "total_amount": 200000
}

po_data = {
    "buyer": "XYZ Company",
    "supplier": "ABC Furniture",
    "total_amount": 200000
}

print("\nTEST 3: MISSING INFORMATION")

result = reconcile_invoice_with_po(invoice_data, po_data)
print(result)
