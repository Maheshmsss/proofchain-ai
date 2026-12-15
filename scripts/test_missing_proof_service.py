
from backend.app.database.session import SessionLocal

from backend.app.reconciliation.missing_proof_service import (
    detect_missing_proof_for_purchase_order
)

db = SessionLocal()

try:
    result = detect_missing_proof_for_purchase_order(
        db=db,
        purchase_order_id=1
    )

    print("\nMISSING PROOF DETECTOR DATABASE TEST")
    print(result)

finally:
    db.close()
