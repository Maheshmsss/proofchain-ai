
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.document_processing.purchase_order_pipeline import (
    process_purchase_order_text
)

# Sample Purchase Order text
po_text = """
PURCHASE ORDER

PO Number: PO-001

Buyer: XYZ Company

Supplier: ABC Furniture

PO Date: 01/12/2026

Item: Office Chairs
Quantity: 100
Unit Price: 2000

Total Amount: 200000
"""

# Process the Purchase Order
result = process_purchase_order_text(po_text)

print("PURCHASE ORDER PIPELINE RESULT")
print("--------------------------------")

print("\nEXTRACTED PO DATA:")
for field, value in result["po_data"].items():
    print(f"{field}: {value}")

print("\nVALIDATION RESULT:")
print(result["validation"])
