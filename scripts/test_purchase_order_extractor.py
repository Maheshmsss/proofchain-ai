
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.document_processing.purchase_order_extractor import (
    extract_purchase_order_fields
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

# Extract Purchase Order fields
po_data = extract_purchase_order_fields(po_text)

print("STRUCTURED PURCHASE ORDER DATA")
print("--------------------------------")

for field, value in po_data.items():
    print(f"{field}: {value}")
