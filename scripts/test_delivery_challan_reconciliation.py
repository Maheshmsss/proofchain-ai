
from backend.app.reconciliation.reconciliation_engine import (
    reconcile_delivery_challan_with_po
)

# Test data: both documents contain the same information
challan_data = {
    "po_number": "PO-TEST-004",
    "buyer": "XYZ Company",
    "total_quantity": None
}

po_data = {
    "po_number": "PO-TEST-004",
    "buyer": "XYZ Company",
    "total_quantity": 25
}

result = reconcile_delivery_challan_with_po(
    challan_data,
    po_data
)

print("DELIVERY CHALLAN vs PURCHASE ORDER")
print(result)
