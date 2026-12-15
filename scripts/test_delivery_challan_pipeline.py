from backend.app.document_processing.delivery_challan_pipeline import (
    process_delivery_challan_text
)

sample_text = """
DELIVERY CHALLAN

Challan No: DC-2026-001
PO No: PO-001
Delivery Date: 10/12/2026

Buyer: XYZ Company
Supplier: ABC Furniture

Total Quantity: 25
Received By: Rajesh Kumar
"""

result = process_delivery_challan_text(sample_text)

print(result)