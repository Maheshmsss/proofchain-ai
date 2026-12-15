from datetime import date, timedelta

def test_customer_create_and_list(client):
    response = client.post(
        "/customers/",
        json={"company_name": "Synthetic Test Customer", "email": "test@example.invalid"},
    )
    assert response.status_code == 201
    created = response.json()
    assert created["company_name"] == "Synthetic Test Customer"

    listing = client.get("/customers/")
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json()] == [created["id"]]


def test_summary_uses_invoice_linked_balances_and_counts_overdue(client):
    customer_response = client.post(
        "/customers/", json={"company_name": "Synthetic Summary Customer"}
    )
    assert customer_response.status_code == 201
    customer_id = customer_response.json()["id"]
    today = date.today()
    first = client.post("/invoices/", json={
        "invoice_number": "SYN-001", "customer_id": customer_id,
        "invoice_date": (today - timedelta(days=20)).isoformat(),
        "due_date": (today - timedelta(days=5)).isoformat(),
        "total_amount": "100.00", "status": "Partially Paid",
    })
    second = client.post("/invoices/", json={
        "invoice_number": "SYN-002", "customer_id": customer_id,
        "invoice_date": today.isoformat(),
        "due_date": (today + timedelta(days=10)).isoformat(),
        "total_amount": "50.00", "status": "Pending",
    })
    assert first.status_code == second.status_code == 201
    for invoice, reference, amount in ((first, "SYN-PAY-001", "30.00"), (second, "SYN-PAY-002", "75.00")):
        payment_response = client.post("/payments/", json={
            "invoice_id": invoice.json()["id"], "payment_reference": reference,
            "payment_date": today.isoformat(), "amount": amount,
        })
        assert payment_response.status_code == 201

    response = client.get("/reports/summary")

    assert response.status_code == 200
    summary = response.json()
    assert summary["total_customers"] == 1
    assert summary["total_invoices"] == 2
    assert summary["total_invoice_amount"] == 150
    assert summary["total_payments_received"] == 105
    assert summary["total_outstanding_amount"] == 70
    assert summary["overdue_invoices"] == 1


def test_payment_updates_invoice_status_from_recorded_payments(client):
    customer = client.post(
        "/customers/", json={"company_name": "Synthetic Status Customer"}
    )
    assert customer.status_code == 201
    today = date.today()
    invoice = client.post("/invoices/", json={
        "invoice_number": "SYN-STATUS-001",
        "customer_id": customer.json()["id"],
        "invoice_date": today.isoformat(),
        "due_date": (today + timedelta(days=30)).isoformat(),
        "total_amount": "100.00",
        "status": "Pending",
    })
    assert invoice.status_code == 201
    invoice_id = invoice.json()["id"]

    def current_status() -> str:
        response = client.get(f"/invoices/{invoice_id}")
        assert response.status_code == 200
        return response.json()["status"]

    first_payment = client.post("/payments/", json={
        "invoice_id": invoice_id,
        "payment_reference": "SYN-STATUS-PAY-1",
        "payment_date": today.isoformat(),
        "amount": "40.00",
    })
    assert first_payment.status_code == 201
    assert current_status() == "Partially Paid"

    second_payment = client.post("/payments/", json={
        "invoice_id": invoice_id,
        "payment_reference": "SYN-STATUS-PAY-2",
        "payment_date": today.isoformat(),
        "amount": "60.00",
    })
    assert second_payment.status_code == 201
    assert current_status() == "Paid"

    deleted = client.delete(f"/payments/{second_payment.json()['id']}")
    assert deleted.status_code == 200
    assert current_status() == "Partially Paid"

