from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

from backend.app.models.audit_log import AuditLog
from backend.app.models.customer import Customer
from backend.app.models.delivery import Delivery
from backend.app.models.invoice import Invoice
from backend.app.models.payment import Payment
from backend.app.models.purchase_order import PurchaseOrder


pytestmark = pytest.mark.sqlserver


def _register_tenant(client, label: str):
    suffix = uuid4().hex[:12]
    response = client.post(
        "/auth/register",
        json={
            "organization_name": f"SQL Tenant {label} {suffix}",
            "email": f"sql-{label.lower()}-{suffix}@example.invalid",
            "full_name": f"SQL {label} Owner",
            "password": "strong-password-123",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return body["access_token"], body["user"]


def test_customer_crud_uses_sqlserver_transaction(sqlserver_client, sqlserver_db):
    org_id = sqlserver_client.auth_user["organization_id"]
    actor_email = sqlserver_client.auth_user["email"]
    company = f"SQL integration customer {uuid4().hex}"

    created = sqlserver_client.post(
        "/customers/",
        json={"company_name": company, "email": "integration@example.invalid"},
    )
    assert created.status_code == 201, created.text
    customer_id = created.json()["id"]

    persisted = sqlserver_db.query(Customer).filter(Customer.id == customer_id).one()
    assert persisted.organization_id == org_id

    fetched = sqlserver_client.get(f"/customers/{customer_id}")
    assert fetched.status_code == 200
    assert fetched.json()["company_name"] == company

    updated = sqlserver_client.put(
        f"/customers/{customer_id}",
        json={"company_name": f"{company} updated", "email": "updated@example.invalid"},
    )
    assert updated.status_code == 200
    assert updated.json()["company_name"].endswith("updated")

    audit = (
        sqlserver_db.query(AuditLog)
        .filter(
            AuditLog.entity_type == "Customer",
            AuditLog.entity_id == customer_id,
            AuditLog.action == "UPDATE",
        )
        .one()
    )
    assert audit.organization_id == org_id
    assert audit.actor == actor_email

    deleted = sqlserver_client.delete(f"/customers/{customer_id}")
    assert deleted.status_code == 200
    assert deleted.json()["customer_id"] == customer_id
    assert sqlserver_client.get(f"/customers/{customer_id}").status_code == 404


def test_purchase_order_crud_uses_sqlserver_transaction(sqlserver_client, sqlserver_db):
    org_id = sqlserver_client.auth_user["organization_id"]
    suffix = uuid4().hex
    customer = sqlserver_client.post(
        "/customers/", json={"company_name": f"PO test {suffix}"}
    )
    assert customer.status_code == 201
    customer_id = customer.json()["id"]

    po_number = f"PO-{suffix[:30]}"
    created = sqlserver_client.post(
        "/purchase-orders/",
        json={
            "po_number": po_number,
            "customer_id": customer_id,
            "po_date": date.today().isoformat(),
            "total_amount": "1250.50",
            "total_quantity": "5",
        },
    )
    assert created.status_code == 201, created.text
    po_id = created.json()["id"]

    persisted = sqlserver_db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).one()
    assert persisted.organization_id == org_id

    fetched = sqlserver_client.get(f"/purchase-orders/{po_id}")
    assert fetched.status_code == 200
    assert fetched.json()["po_number"] == po_number

    updated = sqlserver_client.put(
        f"/purchase-orders/{po_id}",
        json={
            "po_number": po_number,
            "customer_id": customer_id,
            "po_date": date.today().isoformat(),
            "total_amount": "1300.25",
            "total_quantity": "5",
        },
    )
    assert updated.status_code == 200
    assert Decimal(str(updated.json()["total_amount"])) == Decimal("1300.25")

    deleted = sqlserver_client.delete(f"/purchase-orders/{po_id}")
    assert deleted.status_code == 200
    assert deleted.json()["purchase_order_id"] == po_id
    assert sqlserver_client.delete(f"/customers/{customer_id}").status_code == 200


def test_invoice_crud_uses_sqlserver_transaction(sqlserver_client, sqlserver_db):
    org_id = sqlserver_client.auth_user["organization_id"]
    suffix = uuid4().hex
    customer = sqlserver_client.post(
        "/customers/", json={"company_name": f"Invoice test {suffix}"}
    )
    assert customer.status_code == 201
    customer_id = customer.json()["id"]

    po = sqlserver_client.post(
        "/purchase-orders/",
        json={
            "po_number": f"INV-PO-{suffix[:26]}",
            "customer_id": customer_id,
            "po_date": date.today().isoformat(),
            "total_amount": "2500.00",
        },
    )
    assert po.status_code == 201
    po_id = po.json()["id"]

    invoice_number = f"INV-{suffix[:30]}"
    created = sqlserver_client.post(
        "/invoices/",
        json={
            "invoice_number": invoice_number,
            "customer_id": customer_id,
            "purchase_order_id": po_id,
            "invoice_date": date.today().isoformat(),
            "due_date": (date.today() + timedelta(days=30)).isoformat(),
            "total_amount": "2500.00",
        },
    )
    assert created.status_code == 201, created.text
    invoice_id = created.json()["id"]

    persisted = sqlserver_db.query(Invoice).filter(Invoice.id == invoice_id).one()
    assert persisted.organization_id == org_id

    fetched = sqlserver_client.get(f"/invoices/{invoice_id}")
    assert fetched.status_code == 200
    assert fetched.json()["invoice_number"] == invoice_number

    updated = sqlserver_client.put(
        f"/invoices/{invoice_id}",
        json={
            "invoice_number": invoice_number,
            "customer_id": customer_id,
            "purchase_order_id": po_id,
            "invoice_date": date.today().isoformat(),
            "due_date": (date.today() + timedelta(days=30)).isoformat(),
            "total_amount": "2499.75",
        },
    )
    assert updated.status_code == 200
    assert Decimal(str(updated.json()["total_amount"])) == Decimal("2499.75")

    deleted = sqlserver_client.delete(f"/invoices/{invoice_id}")
    assert deleted.status_code == 200
    assert deleted.json()["invoice_id"] == invoice_id
    assert sqlserver_client.delete(f"/purchase-orders/{po_id}").status_code == 200
    assert sqlserver_client.delete(f"/customers/{customer_id}").status_code == 200


def test_payment_crud_uses_sqlserver_transaction(sqlserver_client, sqlserver_db):
    org_id = sqlserver_client.auth_user["organization_id"]
    suffix = uuid4().hex
    customer = sqlserver_client.post(
        "/customers/", json={"company_name": f"Payment test {suffix}"}
    )
    assert customer.status_code == 201
    customer_id = customer.json()["id"]

    invoice = sqlserver_client.post(
        "/invoices/",
        json={
            "invoice_number": f"PAY-INV-{suffix[:26]}",
            "customer_id": customer_id,
            "invoice_date": date.today().isoformat(),
            "due_date": (date.today() + timedelta(days=30)).isoformat(),
            "total_amount": "500.00",
        },
    )
    assert invoice.status_code == 201
    invoice_id = invoice.json()["id"]

    payment_ref = f"PAY-{suffix[:30]}"
    created = sqlserver_client.post(
        "/payments/",
        json={
            "invoice_id": invoice_id,
            "payment_reference": payment_ref,
            "payment_date": date.today().isoformat(),
            "amount": "125.25",
            "payment_method": "Bank transfer",
        },
    )
    assert created.status_code == 201, created.text
    payment_id = created.json()["id"]

    persisted = sqlserver_db.query(Payment).filter(Payment.id == payment_id).one()
    assert persisted.organization_id == org_id

    fetched = sqlserver_client.get(f"/payments/{payment_id}")
    assert fetched.status_code == 200
    assert fetched.json()["payment_reference"] == payment_ref

    updated = sqlserver_client.put(
        f"/payments/{payment_id}",
        json={
            "invoice_id": invoice_id,
            "payment_reference": payment_ref,
            "payment_date": date.today().isoformat(),
            "amount": "126.50",
            "payment_method": "Bank transfer",
        },
    )
    assert updated.status_code == 200
    assert Decimal(str(updated.json()["amount"])) == Decimal("126.50")

    deleted = sqlserver_client.delete(f"/payments/{payment_id}")
    assert deleted.status_code == 200
    assert deleted.json()["payment_id"] == payment_id
    assert sqlserver_client.delete(f"/invoices/{invoice_id}").status_code == 200
    assert sqlserver_client.delete(f"/customers/{customer_id}").status_code == 200


def test_delivery_crud_uses_sqlserver_transaction(sqlserver_client, sqlserver_db):
    org_id = sqlserver_client.auth_user["organization_id"]
    suffix = uuid4().hex
    customer_id = sqlserver_client.post(
        "/customers/", json={"company_name": f"Delivery test {suffix}"}
    ).json()["id"]
    po_id = sqlserver_client.post(
        "/purchase-orders/",
        json={
            "po_number": f"DEL-PO-{suffix[:25]}",
            "customer_id": customer_id,
            "po_date": date.today().isoformat(),
            "total_amount": "900.00",
            "total_quantity": "10",
        },
    ).json()["id"]

    delivery_number = f"DEL-{suffix[:30]}"
    created = sqlserver_client.post(
        "/deliveries/",
        json={
            "delivery_number": delivery_number,
            "customer_id": customer_id,
            "purchase_order_id": po_id,
            "delivery_date": date.today().isoformat(),
            "quantity_delivered": 10,
        },
    )
    assert created.status_code == 201, created.text
    delivery_id = created.json()["id"]

    persisted = sqlserver_db.query(Delivery).filter(Delivery.id == delivery_id).one()
    assert persisted.organization_id == org_id

    fetched = sqlserver_client.get(f"/deliveries/{delivery_id}")
    assert fetched.status_code == 200
    assert fetched.json()["delivery_number"] == delivery_number

    updated = sqlserver_client.put(
        f"/deliveries/{delivery_id}",
        json={
            "delivery_number": delivery_number,
            "customer_id": customer_id,
            "purchase_order_id": po_id,
            "delivery_date": date.today().isoformat(),
            "quantity_delivered": 8,
            "status": "Partial",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["quantity_delivered"] == 8

    deleted = sqlserver_client.delete(f"/deliveries/{delivery_id}")
    assert deleted.status_code == 200
    assert deleted.json()["delivery_id"] == delivery_id
    assert sqlserver_client.delete(f"/purchase-orders/{po_id}").status_code == 200
    assert sqlserver_client.delete(f"/customers/{customer_id}").status_code == 200


def test_sqlserver_tenant_isolation_across_organizations(sqlserver_client):
    token_a = sqlserver_client.headers["Authorization"]
    suffix = uuid4().hex[:16]
    customer_a = sqlserver_client.post(
        "/customers/", json={"company_name": f"Isolated Customer {suffix}"}
    ).json()
    po_a = sqlserver_client.post(
        "/purchase-orders/",
        json={
            "po_number": f"ISO-PO-{suffix}",
            "customer_id": customer_a["id"],
            "po_date": date.today().isoformat(),
            "total_amount": "300.00",
        },
    ).json()
    invoice_a = sqlserver_client.post(
        "/invoices/",
        json={
            "invoice_number": f"ISO-INV-{suffix}",
            "customer_id": customer_a["id"],
            "purchase_order_id": po_a["id"],
            "invoice_date": date.today().isoformat(),
            "due_date": date.today().isoformat(),
            "total_amount": "300.00",
        },
    ).json()
    payment_a = sqlserver_client.post(
        "/payments/",
        json={
            "invoice_id": invoice_a["id"],
            "payment_reference": f"ISO-PAY-{suffix}",
            "payment_date": date.today().isoformat(),
            "amount": "100.00",
        },
    ).json()
    delivery_a = sqlserver_client.post(
        "/deliveries/",
        json={
            "delivery_number": f"ISO-DEL-{suffix}",
            "customer_id": customer_a["id"],
            "purchase_order_id": po_a["id"],
            "delivery_date": date.today().isoformat(),
            "quantity_delivered": 5,
        },
    ).json()

    # Register a second organization on the same SQL Server transaction
    sqlserver_client.headers.pop("Authorization", None)
    token_b, user_b = _register_tenant(sqlserver_client, "B")
    sqlserver_client.headers.update({"Authorization": f"Bearer {token_b}"})

    assert sqlserver_client.get("/customers/").json() == []
    assert sqlserver_client.get(f"/customers/{customer_a['id']}").status_code == 404
    assert sqlserver_client.get(f"/purchase-orders/{po_a['id']}").status_code == 404
    assert sqlserver_client.get(f"/invoices/{invoice_a['id']}").status_code == 404
    assert sqlserver_client.get(f"/payments/{payment_a['id']}").status_code == 404
    assert sqlserver_client.get(f"/deliveries/{delivery_a['id']}").status_code == 404
    assert sqlserver_client.get(f"/investigations/{invoice_a['id']}").status_code == 404
    assert sqlserver_client.get(f"/audit-logs/Invoice/{invoice_a['id']}").status_code == 404
    assert sqlserver_client.get(f"/missing-proof/{po_a['id']}").status_code == 404
    assert sqlserver_client.get(f"/reconciliation/delivery-challan/{po_a['id']}").status_code == 404

    assert sqlserver_client.put(
        f"/customers/{customer_a['id']}",
        json={"company_name": "Cross-Tenant Hijack"},
    ).status_code == 404
    assert sqlserver_client.delete(f"/deliveries/{delivery_a['id']}").status_code == 404
    assert sqlserver_client.post(
        "/invoices/",
        json={
            "invoice_number": f"FORGED-INV-{suffix}",
            "customer_id": customer_a["id"],
            "invoice_date": date.today().isoformat(),
            "due_date": date.today().isoformat(),
            "total_amount": "10.00",
        },
    ).status_code == 404

    summary_b = sqlserver_client.get("/reports/summary").json()
    assert summary_b["total_customers"] == 0
    assert summary_b["total_invoices"] == 0
    assert user_b["organization_id"] != sqlserver_client.auth_user["organization_id"]

    # Restore Tenant A header cleanly
    sqlserver_client.headers.update({"Authorization": token_a})


def test_sqlserver_session_and_nested_commit_rollback(sqlserver_db):
    assert sqlserver_db.execute(text("SELECT 1")).scalar_one() == 1
    table_name = f"#ProofChainTest_{uuid4().hex}"
    sqlserver_db.execute(text(
        f"CREATE TABLE {table_name} "
        "(id INT NOT NULL PRIMARY KEY, label NVARCHAR(20) NOT NULL)"
    ))
    sqlserver_db.commit()
    sqlserver_db.execute(text(f"INSERT INTO {table_name} (id,label) VALUES (1,'commit')"))
    sqlserver_db.commit()
    sqlserver_db.execute(text(f"INSERT INTO {table_name} (id,label) VALUES (2,'rollback')"))
    sqlserver_db.rollback()
    assert sqlserver_db.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar_one() == 1
    sqlserver_db.execute(text(f"DROP TABLE {table_name}"))
    sqlserver_db.commit()
