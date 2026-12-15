from datetime import date

import pytest
from fastapi import HTTPException

from backend.app.api.routes import documents as documents_route
from backend.app.api.routes.documents import _safe_document_path
from backend.app.models.evidence import Evidence


def _register(client, organization_name, email):
    response = client.post(
        "/auth/register",
        json={
            "organization_name": organization_name,
            "email": email,
            "full_name": f"{organization_name} Owner",
            "password": "strong-password-123",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return body["access_token"], body["user"]["organization_id"]


def _use(client, token):
    client.headers.update({"Authorization": f"Bearer {token}"})


def test_organizations_are_isolated_for_core_records(client):
    token_a, _ = _register(client, "Tenant A", "owner@tenant-a.example")
    token_b, _ = _register(client, "Tenant B", "owner@tenant-b.example")

    _use(client, token_a)
    customer_a = client.post("/customers/", json={"company_name": "Customer A"}).json()
    po_a = client.post(
        "/purchase-orders/",
        json={
            "po_number": "PO-A-001",
            "customer_id": customer_a["id"],
            "po_date": date.today().isoformat(),
            "total_amount": "100.00",
        },
    ).json()
    invoice_a = client.post(
        "/invoices/",
        json={
            "invoice_number": "INV-A-001",
            "customer_id": customer_a["id"],
            "purchase_order_id": po_a["id"],
            "invoice_date": date.today().isoformat(),
            "due_date": date.today().isoformat(),
            "total_amount": "100.00",
        },
    ).json()
    payment_a = client.post(
        "/payments/",
        json={
            "invoice_id": invoice_a["id"],
            "payment_reference": "PAY-A-001",
            "payment_date": date.today().isoformat(),
            "amount": "20.00",
        },
    ).json()
    delivery_a = client.post(
        "/deliveries/",
        json={
            "delivery_number": "DEL-A-001",
            "customer_id": customer_a["id"],
            "purchase_order_id": po_a["id"],
            "delivery_date": date.today().isoformat(),
            "quantity_delivered": 5,
        },
    ).json()

    _use(client, token_b)
    assert client.get("/customers/").json() == []
    assert client.get("/purchase-orders/").json() == []
    assert client.get("/invoices/").json() == []
    assert client.get("/payments/").json() == []
    assert client.get("/deliveries/").json() == []
    assert client.get("/investigations/").json() == []
    assert client.get(f"/customers/{customer_a['id']}").status_code == 404
    assert client.get(f"/purchase-orders/{po_a['id']}").status_code == 404
    assert client.get(f"/invoices/{invoice_a['id']}").status_code == 404
    assert client.get(f"/payments/{payment_a['id']}").status_code == 404
    assert client.get(f"/deliveries/{delivery_a['id']}").status_code == 404
    assert client.get(f"/investigations/{invoice_a['id']}").status_code == 404
    assert client.get(f"/audit-logs/Invoice/{invoice_a['id']}").status_code == 404
    assert client.get(f"/missing-proof/{po_a['id']}").status_code == 404
    assert client.get(f"/reconciliation/delivery-challan/{po_a['id']}").status_code == 404
    assert client.get("/reports/summary").json()["total_customers"] == 0
    assert client.get("/reports/summary").json()["total_invoices"] == 0

    # Cross-tenant writes and foreign-key associations must be rejected.
    assert client.put(
        f"/customers/{customer_a['id']}",
        json={"company_name": "Hijacked", "email": "attacker@example.invalid"},
    ).status_code == 404
    assert client.put(
        f"/purchase-orders/{po_a['id']}",
        json={
            "po_number": "HIJACK-PO",
            "customer_id": customer_a["id"],
            "po_date": date.today().isoformat(),
            "total_amount": "1.00",
        },
    ).status_code == 404
    assert client.put(
        f"/deliveries/{delivery_a['id']}",
        json={
            "delivery_number": "HIJACK-DEL",
            "customer_id": customer_a["id"],
            "purchase_order_id": po_a["id"],
            "delivery_date": date.today().isoformat(),
            "quantity_delivered": 1,
        },
    ).status_code == 404
    assert client.delete(f"/payments/{payment_a['id']}").status_code == 404
    assert client.delete(f"/deliveries/{delivery_a['id']}").status_code == 404
    assert client.post(
        "/purchase-orders/",
        json={
            "po_number": "CROSS-PO-001",
            "customer_id": customer_a["id"],
            "po_date": date.today().isoformat(),
            "total_amount": "10.00",
        },
    ).status_code == 404
    assert client.post(
        "/invoices/",
        json={
            "invoice_number": "CROSS-INV-001",
            "customer_id": customer_a["id"],
            "invoice_date": date.today().isoformat(),
            "due_date": date.today().isoformat(),
            "total_amount": "10.00",
        },
    ).status_code == 404
    assert client.post(
        "/payments/",
        json={
            "invoice_id": invoice_a["id"],
            "payment_reference": "CROSS-PAY-001",
            "payment_date": date.today().isoformat(),
            "amount": "10.00",
        },
    ).status_code == 404
    assert client.post(
        "/deliveries/",
        json={
            "delivery_number": "CROSS-DEL-001",
            "customer_id": customer_a["id"],
            "purchase_order_id": po_a["id"],
            "delivery_date": date.today().isoformat(),
            "quantity_delivered": 1,
        },
    ).status_code == 404
    forged = client.post(
        "/customers/",
        json={"company_name": "Forged", "organization_id": 1},
    )
    assert forged.status_code == 201
    assert client.get("/customers/").json()[-1]["company_name"] == "Forged"

    # Tenant A's audit logs must record the user's email and stay isolated from Tenant B.
    _use(client, token_a)
    logs_a = client.get("/audit-logs/entity/Customer").json()
    assert any(log["actor"] == "owner@tenant-a.example" for log in logs_a)
    _use(client, token_b)
    logs_b = client.get("/audit-logs/").json()
    assert all(log["entity_id"] != customer_a["id"] or log["entity_type"] != "Customer" for log in logs_b)


def test_cross_tenant_document_association_is_rejected(client, tmp_path, monkeypatch):
    monkeypatch.setattr(documents_route, "UPLOAD_DIR", tmp_path)
    token_a, _ = _register(client, "Documents A", "owner@documents-a.example")
    token_b, _ = _register(client, "Documents B", "owner@documents-b.example")

    _use(client, token_a)
    customer_a = client.post("/customers/", json={"company_name": "Document Customer A"}).json()
    po_a = client.post(
        "/purchase-orders/",
        json={
            "po_number": "DOC-PO-A",
            "customer_id": customer_a["id"],
            "po_date": date.today().isoformat(),
            "total_amount": "50.00",
        },
    ).json()
    invoice_a = client.post(
        "/invoices/",
        json={
            "invoice_number": "DOC-INV-A",
            "customer_id": customer_a["id"],
            "purchase_order_id": po_a["id"],
            "invoice_date": date.today().isoformat(),
            "due_date": date.today().isoformat(),
            "total_amount": "50.00",
        },
    ).json()

    _use(client, token_b)
    response = client.post(
        "/documents/upload",
        data={"document_category": "invoice", "invoice_id": str(invoice_a["id"])},
        files={"file": ("cross-tenant.csv", b"invoice_number,total_amount\nX,50\n", "text/csv")},
    )
    assert response.status_code == 404

    _use(client, token_a)
    uploaded_inv_a = client.post(
        "/documents/upload",
        data={"document_category": "invoice", "invoice_id": str(invoice_a["id"])},
        files={"file": ("tenant-a-inv.csv", b"invoice_number,total_amount\nA,50\n", "text/csv")},
    )
    assert uploaded_inv_a.status_code == 200
    evidence_a = uploaded_inv_a.json()["id"]

    uploaded_po_a = client.post(
        "/documents/upload",
        data={"document_category": "purchase_order", "purchase_order_id": str(po_a["id"])},
        files={"file": ("tenant-a-po.csv", b"po_number,total_amount\nPO-A,50\n", "text/csv")},
    )
    assert uploaded_po_a.status_code == 200
    evidence_po_a = uploaded_po_a.json()["id"]

    rel_a = client.post(
        "/evidence-graph/relationships",
        json={
            "source_evidence_id": evidence_a,
            "target_evidence_id": evidence_po_a,
            "relationship_type": "invoice_matches_purchase_order",
        },
    )
    assert rel_a.status_code == 200
    rel_id_a = rel_a.json()["relationship_id"]

    _use(client, token_b)
    assert client.get("/documents/").json() == []
    assert client.get(f"/documents/{evidence_a}").status_code == 404
    assert client.get(f"/documents/{evidence_a}/download").status_code == 404
    assert client.get(f"/documents/{evidence_a}/preview").status_code == 404
    assert client.post(f"/documents/{evidence_a}/extract").status_code == 404
    graph = client.get("/evidence-graph/visualization")
    assert graph.status_code == 200
    assert graph.json()["total_nodes"] == 0
    assert client.get("/evidence-graph/relationships").json()["total_relationships"] == 0
    assert client.get("/evidence-graph/relationships/search").json()["total_relationships"] == 0
    assert client.get("/evidence-graph/suggestions").json()["total_suggestions"] == 0
    assert client.get(f"/evidence-graph/evidence/{evidence_a}/connections").status_code == 404
    assert client.get(f"/evidence-graph/relationships/{rel_id_a}/validate").status_code == 404
    assert client.get(f"/evidence-graph/relationships/{rel_id_a}/history").status_code == 404
    assert (
        client.patch(
            f"/evidence-graph/relationships/{rel_id_a}/verify",
            json={"verification_status": "verified"},
        ).status_code
        == 404
    )
    relationship = client.post(
        "/evidence-graph/relationships",
        json={
            "source_evidence_id": evidence_a,
            "target_evidence_id": evidence_po_a,
            "relationship_type": "invoice_matches_purchase_order",
        },
    )
    assert relationship.status_code == 404


def test_document_upload_validates_signature_and_sanitizes_filename(client, tmp_path, monkeypatch):
    monkeypatch.setattr(documents_route, "UPLOAD_DIR", tmp_path)
    customer = client.post("/customers/", json={"company_name": "Upload Security Customer"}).json()
    invoice = client.post(
        "/invoices/",
        json={
            "invoice_number": "UPLOAD-SEC-001",
            "customer_id": customer["id"],
            "invoice_date": date.today().isoformat(),
            "due_date": date.today().isoformat(),
            "total_amount": "10.00",
        },
    ).json()
    invalid = client.post(
        "/documents/upload",
        data={"document_category": "invoice", "invoice_id": str(invoice["id"])},
        files={"file": ("fake.pdf", b"not a pdf", "application/pdf")},
    )
    assert invalid.status_code == 400
    valid = client.post(
        "/documents/upload",
        data={"document_category": "invoice", "invoice_id": str(invoice["id"])},
        files={"file": ("../../safe.csv", b"invoice_number,total_amount\nS,10\n", "text/csv")},
    )
    assert valid.status_code == 200
    assert valid.json()["document_name"] == "safe.csv"


def test_document_path_traversal_is_rejected():
    document = Evidence(file_path="C:/outside-proofchain-secret.txt")
    with pytest.raises(HTTPException) as error:
        _safe_document_path(document)
    assert error.value.status_code == 404
