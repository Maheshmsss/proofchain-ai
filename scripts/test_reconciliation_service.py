
from backend.app.database.session import SessionLocal

from backend.app.reconciliation.reconciliation_service import (
    reconcile_invoice_documents
)


db = SessionLocal()

try:
    result = reconcile_invoice_documents(
        db=db,
        invoice_id=1
    )

    print("\nRECONCILIATION RESULT")
    print(result)

finally:
    db.close()
