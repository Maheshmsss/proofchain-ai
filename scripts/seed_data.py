
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from backend.app.database.session import engine
from backend.app.models.customer import Customer
from backend.app.models.invoice import Invoice
from backend.app.models.purchase_order import PurchaseOrder
from backend.app.models.delivery import Delivery
from backend.app.models.payment import Payment
from backend.app.models.audit_log import AuditLog


def seed_data():

    with Session(engine) as session:

        try:
            # 1. Create or get customer
            customer = session.query(Customer).filter(
                Customer.company_name == "XYZ Company"
            ).first()

            if not customer:
                customer = Customer(
                    company_name="XYZ Company",
                    email="xyz@example.com",
                    phone="9876543210",
                    address="Bhubaneswar, Odisha"
                )

                session.add(customer)
                session.flush()

            # 2. Create or get invoice
            invoice = session.query(Invoice).filter(
                Invoice.invoice_number == "INV-001"
            ).first()

            if not invoice:
                invoice = Invoice(
                    invoice_number="INV-001",
                    customer_id=customer.id,
                    invoice_date=date(2026, 12, 1),
                    due_date=date(2026, 12, 15),
                    total_amount=Decimal("200000.00"),
                    status="Partially Paid"
                )

                session.add(invoice)
                session.flush()

            # 3. Create or get purchase order
            purchase_order = session.query(PurchaseOrder).filter(
                PurchaseOrder.po_number == "PO-001"
            ).first()

            if not purchase_order:
                purchase_order = PurchaseOrder(
                    po_number="PO-001",
                    customer_id=customer.id,
                    po_date=date(2026, 11, 28),
                    total_amount=Decimal("200000.00"),
                    status="Approved"
                )

                session.add(purchase_order)
                session.flush()

            # 4. Create or get delivery
            delivery = session.query(Delivery).filter(
                Delivery.delivery_number == "DC-001"
            ).first()

            if not delivery:
                delivery = Delivery(
                    delivery_number="DC-001",
                    customer_id=customer.id,
                    purchase_order_id=purchase_order.id,
                    delivery_date=date(2026, 12, 2),
                    quantity_delivered=100,
                    status="Delivered"
                )

                session.add(delivery)

            # 5. Create or get payment
            payment = session.query(Payment).filter(
                Payment.payment_reference == "PAY-001"
            ).first()

            if not payment:
                payment = Payment(
                    invoice_id=invoice.id,
                    payment_reference="PAY-001",
                    payment_date=date(2026, 12, 5),
                    amount=Decimal("100000.00"),
                    payment_method="Bank Transfer",
                    status="Received"
                )

                session.add(payment)

            # 6. Create audit log only if sample log is absent
            audit = session.query(AuditLog).filter(
                AuditLog.action == "CREATE",
                AuditLog.entity_type == "Invoice",
                AuditLog.entity_id == invoice.id
            ).first()

            if not audit:
                audit = AuditLog(
                    actor="Admin",
                    action="CREATE",
                    entity_type="Invoice",
                    entity_id=invoice.id,
                    details="Created sample invoice INV-001"
                )

                session.add(audit)

            # Save all changes
            session.commit()

            print("Seed data process completed successfully!")
            print("Customer: XYZ Company")
            print("Invoice: INV-001")
            print("Purchase Order: PO-001")
            print("Delivery: DC-001")
            print("Payment: PAY-001")
            print("Existing records were not duplicated.")

        except Exception:
            session.rollback()
            raise


if __name__ == "__main__":
    seed_data()
