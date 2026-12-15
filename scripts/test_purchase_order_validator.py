
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.document_processing.purchase_order_validator import (
    validate_purchase_order
)

# Test 1: Valid Purchase Order
valid_po = {
    "po_number": "PO-001",
    "buyer": "XYZ Company",
    "supplier": "ABC Furniture",
    "po_date": "01/12/2026",
    "total_amount": 200000.0
}

# Test 2: Invalid Purchase Order
invalid_po = {
    "po_number": None,
    "buyer": "XYZ Company",
    "supplier": "ABC Furniture",
    "po_date": "45/15/2026",
    "total_amount": -200000.0
}

print("TEST 1: VALID PURCHASE ORDER")
print("----------------------------")
print(validate_purchase_order(valid_po))

print("\nTEST 2: INVALID PURCHASE ORDER")
print("------------------------------")
print(validate_purchase_order(invalid_po))
