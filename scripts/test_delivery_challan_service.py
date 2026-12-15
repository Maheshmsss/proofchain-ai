
from backend.app.database.session import SessionLocal
from backend.app.reconciliation.reconciliation_service import (
    reconcile_delivery_challan_documents
)

db = SessionLocal()

try:
    result = reconcile_delivery_challan_documents(
        db=db,
        purchase_order_id=1
    )

    print("\nDELIVERY CHALLAN DATABASE RECONCILIATION")
    print(result)

finally:
    db.close()
