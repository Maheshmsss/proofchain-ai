
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.document_processing.invoice_validator import (
    validate_invoice
)

# Test 1: Correct invoice
correct_invoice = {
    "invoice_number": "12345",
    "subtotal": 870.0,
    "tax": 87.0,
    "total_amount": 957.0
}

# Test 2: Incorrect invoice
incorrect_invoice = {
    "invoice_number": "12346",
    "subtotal": 870.0,
    "tax": 87.0,
    "total_amount": 900.0
}

print("TEST 1: CORRECT INVOICE")
print("-----------------------")
print(validate_invoice(correct_invoice))

print("\nTEST 2: INCORRECT INVOICE")
print("-------------------------")
print(validate_invoice(incorrect_invoice))
