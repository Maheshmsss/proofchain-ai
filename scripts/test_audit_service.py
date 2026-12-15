
from backend.app.database.session import SessionLocal
from backend.app.services.audit_service import create_audit_log


db = SessionLocal()

try:
    audit_log = create_audit_log(
        db=db,
        action="TEST",
        entity_type="Invoice",
        entity_id=1,
        old_values={
            "total_amount": 200000,
            "status": "Pending"
        },
        new_values={
            "total_amount": 180000,
            "status": "Partially Paid"
        },
        actor="Admin",
        details="Testing audit logging service"
    )

    db.commit()

    print("Audit log created successfully!")
    print("Audit Log ID:", audit_log.id)

except Exception as e:
    db.rollback()
    print("Error:", e)

finally:
    db.close()
