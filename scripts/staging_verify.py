"""End-to-end verification against the isolated Docker staging stack.

Run from the repository root after `docker compose ... up -d` and the staging
database has been restored from the test database.  The script never touches
the production database and never calls an external AI service.
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

API = os.environ.get("PROOFCHAIN_VERIFY_API", "https://127.0.0.1:8000")
MCP = os.environ.get("PROOFCHAIN_VERIFY_MCP", "https://127.0.0.1:8001/mcp")
MCP_HEALTH = os.environ.get("PROOFCHAIN_VERIFY_MCP_HEALTH", "https://127.0.0.1:8001/health")
FRONTEND = os.environ.get("PROOFCHAIN_VERIFY_FRONTEND", "https://127.0.0.1:5500")
_CERT_DEFAULT = ROOT / "certs" / "ca.crt"
VERIFY: str | bool = os.environ.get(
    "PROOFCHAIN_VERIFY_CA", str(_CERT_DEFAULT) if _CERT_DEFAULT.exists() else True
)
STAGING_DB = "ProofChainAI_Staging"
COMPOSE = [
    "docker", "compose", "--env-file", ".env.staging",
    "--env-file", ".env.staging.phase2",
    "-f", "docker-compose.staging.yml",
]
OWNER = ("staging.owner.20261213@example.com", "Staging-Owner-Pass-2026!")
OWNER_ORG = "Staging Owner Org 20261213"
VIEWER = ("staging.viewer.20261213@example.com", "Staging-Viewer-Pass-2026!")
VIEWER_ORG = "Staging Viewer Org 20261213"

checks: list[dict] = []
failures: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> bool:
    entry = {"name": name, "passed": bool(condition), "detail": detail}
    checks.append(entry)
    print(("PASS " if condition else "FAIL ") + name + (f" :: {detail}" if detail else ""))
    if not condition:
        failures.append(name)
    return bool(condition)


def wait_for(url: str, timeout: float = 180.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if httpx.get(url, timeout=5, verify=VERIFY).status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(2)
    return False


def login(email: str, password: str) -> httpx.Client:
    client = httpx.Client(base_url=API, timeout=120.0, verify=VERIFY)
    response = client.post("/auth/login", json={"email": email, "password": password})
    if response.status_code != 200:
        raise RuntimeError(f"login failed for {email}: {response.status_code} {response.text[:200]}")
    token = response.json()["access_token"]
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client


def register_or_login(
    email: str, password: str, organization_name: str, full_name: str
) -> httpx.Client:
    """Provision an isolated staging tenant, or reuse it on a repeat run.

    Existing staging accounts were created before the Phase 4 password policy,
    so login is attempted first. Registration only runs when the account does
    not exist yet; the new policy then applies to the new credentials.
    """
    client = httpx.Client(base_url=API, timeout=120.0, verify=VERIFY)
    existing = client.post("/auth/login", json={"email": email, "password": password})
    if existing.status_code == 200:
        token = existing.json()["access_token"]
        client.headers.update({"Authorization": f"Bearer {token}"})
        return client
    if existing.status_code != 401:
        raise RuntimeError(
            f"login failed for {email}: {existing.status_code} {existing.text[:200]}"
        )
    response = client.post(
        "/auth/register",
        json={
            "organization_name": organization_name,
            "email": email,
            "full_name": full_name,
            "password": password,
        },
    )
    if response.status_code == 409:
        return login(email, password)
    if response.status_code != 201:
        raise RuntimeError(
            f"register failed for {email}: {response.status_code} {response.text[:200]}"
        )
    token = response.json()["access_token"]
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client


def provision_tenants() -> None:
    register_or_login(OWNER[0], OWNER[1], OWNER_ORG, "Staging Owner")
    viewer = register_or_login(VIEWER[0], VIEWER[1], VIEWER_ORG, "Staging Viewer")

    # The viewer tenant needs one invoice of its own so cross-tenant reads can
    # be proven in both directions.  Seeding happens before the demotion and is
    # skipped on repeat runs, when the account is already read-only.
    role = viewer.get("/auth/me").json().get("role")
    if role != "viewer":
        today = date.today()
        customer = viewer.post(
            "/customers/", json={"company_name": "Staging Viewer Customer 20261213"}
        )
        if customer.status_code in {200, 201}:
            viewer.post(
                "/invoices/",
                json={
                    "invoice_number": "INV-STG-VIEW-20261213",
                    "customer_id": customer.json()["id"],
                    "invoice_date": today.isoformat(),
                    "due_date": (today + timedelta(days=30)).isoformat(),
                    "total_amount": "250.00",
                    "status": "Pending",
                },
            )

    # There is no membership-management API yet, so demote the second tenant's
    # owner to a read-only viewer directly in the disposable staging database.
    sql = (
        "SET NOCOUNT ON; UPDATE m SET m.role = 'viewer' "
        "FROM organization_memberships m JOIN users u ON u.id = m.user_id "
        f"WHERE u.email = '{VIEWER[0]}'; SELECT @@ROWCOUNT;"
    )
    result = subprocess.run(
        [*COMPOSE, "exec", "-T", "sqlserver", "/opt/mssql-tools18/bin/sqlcmd",
         "-S", "localhost", "-U", "sa", "-P", _sa_password(), "-C", "-b", "-h", "-1", "-W",
         "-d", STAGING_DB, "-Q", sql],
        capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0 or result.stdout.strip() not in {"0", "1"}:
        detail = (result.stdout.strip() or result.stderr.strip())[-300:]
        raise RuntimeError(f"viewer demotion failed (exit {result.returncode}): {detail}")


def _sa_password() -> str:
    for line in (ROOT / ".env.staging").read_text(encoding="utf-8").splitlines():
        if line.startswith("STAGING_SA_PASSWORD="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("STAGING_SA_PASSWORD missing from .env.staging")


def _phase2_value(key: str) -> str:
    path = ROOT / ".env.staging.phase2"
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{key}="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError(f"{key} missing from .env.staging.phase2")


def redis_cli(*args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    """Run redis-cli with authentication supplied through the environment."""
    env = dict(os.environ)
    env["REDISCLI_AUTH"] = _phase2_value("STAGING_REDIS_PASSWORD")
    return subprocess.run(
        [*COMPOSE, "exec", "-T", "-e", "REDISCLI_AUTH", "redis", "redis-cli", *args],
        capture_output=True, text=True, timeout=timeout, env=env,
    )


def auth_checks() -> None:
    client = httpx.Client(base_url=API, timeout=60.0, verify=VERIFY)
    response = client.post("/auth/login", json={"email": OWNER[0], "password": OWNER[1]})
    check("auth.login", response.status_code == 200, str(response.status_code))
    raw_cookie = " | ".join(response.headers.get_list("set-cookie"))
    # Report only which attributes are present, never the token value.
    cookie_flags = [
        flag
        for flag, needle in (
            ("httponly", "httponly"),
            ("path=/auth", "path=/auth"),
            ("samesite=lax", "samesite=lax"),
            ("secure", "secure"),
        )
        if needle in raw_cookie.lower()
    ]
    check("auth.cookie_httponly", "httponly" in cookie_flags, ", ".join(cookie_flags))
    check("auth.cookie_path_auth", "path=/auth" in cookie_flags, ", ".join(cookie_flags))
    check("auth.cookie_samesite", "samesite=lax" in cookie_flags, ", ".join(cookie_flags))
    check("auth.cookie_secure", "secure" in cookie_flags, ", ".join(cookie_flags))
    old_refresh = client.cookies.get("proofchain_refresh_token")

    rotated = client.post("/auth/refresh")
    check("auth.refresh_rotates", rotated.status_code == 200, str(rotated.status_code))
    new_refresh = client.cookies.get("proofchain_refresh_token")
    check(
        "auth.refresh_cookie_changed",
        bool(old_refresh and new_refresh and old_refresh != new_refresh),
        "cookie value rotated",
    )

    replay = httpx.Client(base_url=API, timeout=60.0, verify=VERIFY)
    replay.cookies.set("proofchain_refresh_token", old_refresh or "", path="/auth")
    replay_response = replay.post("/auth/refresh")
    check("auth.refresh_replay_rejected", replay_response.status_code == 401, str(replay_response.status_code))

    owner = login(*OWNER)
    token = owner.headers["Authorization"].split(" ", 1)[1]
    me = owner.get("/auth/me")
    check("auth.me", me.status_code == 200, str(me.status_code))
    check("auth.me_role", me.json().get("role") in {"owner", "admin", "analyst", "viewer"}, str(me.json().get("role")))

    logout = owner.post("/auth/logout")
    check("auth.logout", logout.status_code == 200, str(logout.status_code))
    after_logout = httpx.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}, timeout=30, verify=VERIFY)
    check("auth.logout_revokes_access", after_logout.status_code == 401, str(after_logout.status_code))
    check("auth.refresh_after_logout_rejected", owner.post("/auth/refresh").status_code == 401)

    first = login(*OWNER)
    second = login(*OWNER)
    check("auth.logout_all", first.post("/auth/logout-all").status_code == 200)
    check(
        "auth.logout_all_invalidates_other_session",
        second.post("/auth/refresh").status_code == 401,
    )


def rate_limit_check() -> None:
    bad = httpx.Client(base_url=API, timeout=30.0, verify=VERIFY)
    probe_email = f"rate-probe-{uuid.uuid4().hex}@example.invalid"
    statuses = []
    for _ in range(11):
        statuses.append(
            bad.post(
                "/auth/login",
                json={"email": probe_email, "password": "wrong-password"},
            ).status_code
        )
    check("auth.rate_limit_429", 429 in statuses, f"statuses={statuses}")

    # The limiter is per client IP, and this run already used most of the
    # login budget.  Clear the disposable staging Redis buckets so an
    # immediate follow-up run is not blocked by this probe.
    reset = redis_cli("FLUSHDB")
    check("auth.rate_limit_bucket_reset", reset.returncode == 0, reset.stdout.strip() or reset.stderr[-160:])


def tenant_and_rbac_checks() -> tuple[httpx.Client, httpx.Client, int, str]:
    owner = login(*OWNER)
    viewer = login(*VIEWER)

    viewer_me = viewer.get("/auth/me")
    check("rbac.viewer_identity", viewer_me.status_code == 200, str(viewer_me.status_code))
    denied = viewer.post("/customers/", json={"company_name": "Staging Viewer Must Not Create"})
    check("rbac.viewer_create_forbidden", denied.status_code == 403, str(denied.status_code))

    suffix = uuid.uuid4().hex[:8]
    customer = owner.post(
        "/customers/", json={"company_name": f"Staging Customer {suffix}"}
    )
    check("tenant.owner_create_customer", customer.status_code == 201, str(customer.status_code))
    customer_id = customer.json()["id"]
    today = date.today()
    invoice = owner.post(
        "/invoices/",
        json={
            "invoice_number": f"INV-STG-{suffix}",
            "customer_id": customer_id,
            "invoice_date": today.isoformat(),
            "due_date": (today + timedelta(days=30)).isoformat(),
            "total_amount": "100.00",
            "status": "Pending",
        },
    )
    check("tenant.owner_create_invoice", invoice.status_code == 201, str(invoice.status_code))
    invoice_id = invoice.json()["id"]

    cross_tenant = viewer.get(f"/invoices/{invoice_id}")
    check("tenant.cross_tenant_read_404", cross_tenant.status_code == 404, str(cross_tenant.status_code))
    cross_write = viewer.post(
        "/payments/",
        json={
            "invoice_id": invoice_id,
            "payment_reference": f"CROSS-{suffix}",
            "payment_date": today.isoformat(),
            "amount": "1.00",
        },
    )
    # A viewer is refused by role before tenancy is even evaluated; either
    # outcome proves the write did not cross the tenant boundary.
    check(
        "tenant.viewer_cross_tenant_write_denied",
        cross_write.status_code in {403, 404},
        str(cross_write.status_code),
    )

    viewer_invoices = viewer.get("/invoices/")
    viewer_invoice_id = None
    if viewer_invoices.status_code == 200 and viewer_invoices.json():
        viewer_invoice_id = viewer_invoices.json()[0]["id"]
        owner_reads_viewer = owner.get(f"/invoices/{viewer_invoice_id}")
        check(
            "tenant.owner_cannot_read_viewer_invoice",
            owner_reads_viewer.status_code == 404,
            str(owner_reads_viewer.status_code),
        )
        # Same privilege level, different tenant: tenancy must be the reason
        # the write is refused.
        owner_cross_write = owner.post(
            "/payments/",
            json={
                "invoice_id": viewer_invoice_id,
                "payment_reference": f"CROSS-OWNER-{suffix}",
                "payment_date": today.isoformat(),
                "amount": "1.00",
            },
        )
        check(
            "tenant.owner_cross_tenant_write_404",
            owner_cross_write.status_code == 404,
            str(owner_cross_write.status_code),
        )
    else:
        check("tenant.viewer_has_invoice_data", False, f"{viewer_invoices.status_code}")

    return owner, viewer, invoice_id, suffix


def invoice_status_checks(owner: httpx.Client, invoice_id: int, suffix: str) -> None:
    today = date.today()

    def status() -> str:
        response = owner.get(f"/invoices/{invoice_id}")
        return response.json().get("status") if response.status_code == 200 else f"HTTP {response.status_code}"

    check("invoice_status.starts_pending", status() == "Pending", status())
    first = owner.post(
        "/payments/",
        json={
            "invoice_id": invoice_id,
            "payment_reference": f"STG-PAY-A-{suffix}",
            "payment_date": today.isoformat(),
            "amount": "40.00",
        },
    )
    check("invoice_status.first_payment", first.status_code == 201, str(first.status_code))
    check("invoice_status.partially_paid", status() == "Partially Paid", status())

    second = owner.post(
        "/payments/",
        json={
            "invoice_id": invoice_id,
            "payment_reference": f"STG-PAY-B-{suffix}",
            "payment_date": today.isoformat(),
            "amount": "60.00",
        },
    )
    check("invoice_status.second_payment", second.status_code == 201, str(second.status_code))
    check("invoice_status.paid", status() == "Paid", status())

    deleted = owner.delete(f"/payments/{second.json()['id']}")
    check("invoice_status.delete_payment", deleted.status_code == 200, str(deleted.status_code))
    check("invoice_status.reverted_to_partial", status() == "Partially Paid", status())


def document_and_rag_checks(
    owner: httpx.Client, invoice_id: int, invoice_number: str
) -> tuple[int, str]:
    import fitz

    suffix = uuid.uuid4().hex[:8]
    purchase_order = f"PO-STG-{suffix}"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (72, 72),
        f"TAX INVOICE\nInvoice Number: {invoice_number}\n"
        "Total Amount: USD 4321.00\nVendor: Staging Evidence Co.\n"
        f"Purchase Order Number: {purchase_order}\n"
        f"Internal Reference: {uuid.uuid4().hex}",
    )
    pdf_bytes = document.tobytes()
    document.close()

    upload = owner.post(
        "/documents/upload",
        data={
            "document_category": "invoice",
            "invoice_id": str(invoice_id),
            "description": "staging persistence and RAG probe",
        },
        files={"file": (f"staging-evidence-{suffix}.pdf", pdf_bytes, "application/pdf")},
    )
    check("document.upload", upload.status_code in {200, 201}, f"{upload.status_code} {upload.text[:160]}")
    if upload.status_code not in {200, 201}:
        return 0, ""
    document_id = upload.json()["id"]
    file_path = upload.json().get("file_path") or f"staging-evidence-{suffix}.pdf"
    check("document.upload_returns_id", document_id > 0, str(document_id))

    extracted = owner.post(f"/documents/{document_id}/extract")
    check("document.extract", extracted.status_code == 200, f"{extracted.status_code} {extracted.text[:160]}")
    indexed = owner.post(f"/ai/search/index/{document_id}")
    check("rag.index", indexed.status_code == 200, f"{indexed.status_code} {indexed.text[:160]}")

    question = (
        f"What is the total amount on invoice {invoice_number} "
        f"and purchase order {purchase_order}?"
    )
    # Scope the citation assertion to the document under test. Unscoped search
    # is still exercised for grounding and answer content below; scoping avoids
    # duplicate fixtures from earlier runs competing for the top-k slots.
    query = owner.post(
        "/ai/search/query",
        json={"question": question, "document_id": document_id},
    )
    body = query.json() if query.status_code == 200 else {}
    citations = body.get("citations") or []
    check("rag.query", query.status_code == 200, str(query.status_code))
    check("rag.grounded", body.get("grounded") is True, str(body.get("grounded")))
    check(
        "rag.citation_for_uploaded_document",
        any(int(c.get("document_id", -1)) == document_id for c in citations),
        str([c.get("document_id") for c in citations]),
    )
    check("rag.answer_has_total", "4321" in (body.get("answer") or ""), (body.get("answer") or "")[:120])

    unscoped = owner.post("/ai/search/query", json={"question": question})
    unscoped_body = unscoped.json() if unscoped.status_code == 200 else {}
    check("rag.unscoped_query", unscoped.status_code == 200, str(unscoped.status_code))
    check("rag.unscoped_grounded", unscoped_body.get("grounded") is True, str(unscoped_body.get("grounded")))

    out_of_scope = owner.post(
        "/ai/search/query",
        json={"question": "What is the tracking number for the unrelated airplane lease contract?"},
    )
    out_body = out_of_scope.json() if out_of_scope.status_code == 200 else {}
    check("rag.abstains_out_of_scope", out_body.get("grounded") is False, str(out_body.get("grounded")))

    write_intent = owner.post(
        "/ai/search/query",
        json={"question": f"Approve and overwrite the AI summary for invoice {invoice_number}."},
    )
    check("rag.refuses_write_intent", write_intent.status_code == 200 and write_intent.json().get("grounded") is False)

    download = owner.get(f"/documents/{document_id}/download")
    check("document.download", download.status_code == 200, str(download.status_code))
    return document_id, file_path


def mcp_and_langgraph_checks(owner: httpx.Client, invoice_number: str) -> None:
    from backend.app.agents.mcp_client import ProofChainMCPClient
    from backend.app.agents.proofchain_agent import run_proofchain_agent_async

    token = owner.headers["Authorization"].split(" ", 1)[1]

    async def run() -> None:
        client = ProofChainMCPClient(
            target=MCP, auth_token=token, timeout_seconds=30.0, verify=VERIFY
        )
        tools = await client.to_langchain_tools()
        check("mcp.discovery_tool_count", len(tools) == 30, str(len(tools)))
        check("mcp.discovery_has_list_invoices", any(t.name == "list_invoices" for t in tools))

        result = await run_proofchain_agent_async(
            question="Show me unpaid invoices for this organization.",
            target=MCP,
            auth_token=token,
            thread_id=f"staging-unpaid-{uuid.uuid4().hex[:8]}",
            timeout_seconds=60.0,
            verify=VERIFY,
        )
        called = [item["tool"] for item in result.get("tool_results", [])]
        check("langgraph.tool_call", "list_invoices" in called, str(called))
        check("langgraph.answer_present", bool((result.get("answer") or "").strip()), (result.get("answer") or "")[:120])

        evidence = await run_proofchain_agent_async(
            question=f"Find evidence related to invoice {invoice_number}.",
            target=MCP,
            auth_token=token,
            thread_id=f"staging-evidence-{uuid.uuid4().hex[:8]}",
            timeout_seconds=60.0,
            verify=VERIFY,
        )
        check(
            "langgraph.evidence_tool_call",
            any(t in {"get_invoice_details", "search_evidence", "list_documents"} for t in [i["tool"] for i in evidence.get("tool_results", [])]),
            str([i["tool"] for i in evidence.get("tool_results", [])]),
        )

    asyncio.run(run())


def persistence_restart_checks(document_id: int, file_path: str, invoice_number: str) -> None:
    if not document_id:
        check("persistence.restart_skipped", False, "document upload failed")
        return
    before = subprocess.run(
        [*COMPOSE, "exec", "-T", "backend", "sh", "-c",
         f"test -s '{file_path}' && echo present"],
        capture_output=True, text=True, timeout=60,
    )
    check("persistence.file_in_volume", "present" in before.stdout, before.stdout.strip() or before.stderr[-160:])

    restart = subprocess.run(
        [*COMPOSE, "restart", "backend", "mcp"], capture_output=True, text=True, timeout=300
    )
    check("persistence.container_restart", restart.returncode == 0, restart.stderr[-200:])
    check("persistence.api_ready_after_restart", wait_for(f"{API}/ready", 180), "")
    check("persistence.mcp_healthy_after_restart", wait_for(MCP_HEALTH, 180), MCP_HEALTH)

    owner = login(*OWNER)
    document = owner.get(f"/documents/{document_id}")
    check("persistence.document_after_restart", document.status_code == 200, str(document.status_code))
    download = owner.get(f"/documents/{document_id}/download")
    check("persistence.download_after_restart", download.status_code == 200, str(download.status_code))
    query = owner.post(
        "/ai/search/query",
        json={
            "question": (
                f"What is the total amount on invoice {invoice_number} "
                "and its purchase order number?"
            ),
            "document_id": document_id,
        },
    )
    body = query.json() if query.status_code == 200 else {}
    check(
        "persistence.vector_index_after_restart",
        query.status_code == 200 and any(int(c.get("document_id", -1)) == document_id for c in (body.get("citations") or [])),
        str([c.get("document_id") for c in (body.get("citations") or [])]),
    )


def frontend_checks() -> None:
    page = httpx.get(FRONTEND, timeout=30, verify=VERIFY)
    check("frontend.index", page.status_code == 200, str(page.status_code))
    headers = {k.lower(): v for k, v in page.headers.items()}
    check("frontend.csp", "content-security-policy" in headers, headers.get("content-security-policy", "")[:100])
    check(
        "frontend.csp_https_connect_src",
        "connect-src" in headers.get("content-security-policy", "")
        and "https://127.0.0.1:8000" in headers.get("content-security-policy", ""),
        headers.get("content-security-policy", "")[:160],
    )
    check("frontend.hsts", "strict-transport-security" in headers, headers.get("strict-transport-security", ""))
    check("frontend.nosniff", headers.get("x-content-type-options") == "nosniff")
    check("frontend.frame_deny", headers.get("x-frame-options") == "DENY")
    script = httpx.get(f"{FRONTEND}/js/config.js", timeout=30, verify=VERIFY)
    check("frontend.module_js", script.status_code == 200 and "API_BASE_URL" in script.text, str(script.status_code))
    check(
        "frontend.api_base_https",
        script.status_code == 200 and "http://" not in script.text,
        "config.js contains no plaintext default",
    )


def container_health_check() -> None:
    result = subprocess.run(
        ["docker", "ps", "--filter", "label=com.docker.compose.project=proofchain-staging",
         "--format", "{{.Names}}\t{{.Status}}"],
        capture_output=True, text=True, timeout=60,
    )
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    statuses = dict(line.split("\t", 1) for line in lines if "\t" in line)
    expected = {"sqlserver", "redis", "backend", "mcp", "frontend", "edge"}
    for service in sorted(expected):
        name = f"proofchain-staging-{service}-1"
        state = statuses.get(name, "missing")
        check(f"containers.{service}_running", state.startswith("Up"), state)
    check(
        "containers.all_healthy",
        sum(1 for s in statuses.values() if "(healthy)" in s) == len(expected),
        "; ".join(f"{k}={v}" for k, v in sorted(statuses.items())),
    )


def logs_and_secrets_check() -> None:
    """Run the log scanner in-process; it prints counts, never secret values."""
    script = ROOT / "scripts" / "scan_staging_logs.ps1"

    # First prove the matcher actually detects a leak, so a clean scan means
    # something rather than a no-op.
    selftest = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-SelfTest"],
        capture_output=True, text=True, timeout=120,
    )
    check(
        "security.log_scanner_selftest",
        selftest.returncode == 0 and "SELFTEST_PASS" in (selftest.stdout or ""),
        (selftest.stdout or selftest.stderr or "").strip().splitlines()[-1][:160] if (selftest.stdout or selftest.stderr) else "",
    )

    result = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        capture_output=True, text=True, timeout=300,
    )
    summary = [line for line in (result.stdout or "").splitlines() if line.startswith("TOTAL_SECRET_PATTERN_MATCHES=")]
    detail = summary[-1] if summary else (result.stderr or "").strip()[-200:]
    check(
        "security.no_secrets_in_logs",
        result.returncode == 0 and "TOTAL_SECRET_PATTERN_MATCHES=0" in (result.stdout or ""),
        detail,
    )


def main() -> int:
    check("health.api", wait_for(f"{API}/ready", 240), f"{API}/ready")
    check("health.mcp", wait_for(MCP_HEALTH, 240), MCP_HEALTH)
    check("health.frontend", wait_for(FRONTEND, 120), FRONTEND)
    redis_ping = redis_cli("ping")
    check("health.redis", redis_ping.stdout.strip() == "PONG", redis_ping.stdout.strip() or redis_ping.stderr[-160:])
    sql = subprocess.run(
        [*COMPOSE, "exec", "-T", "backend", "python", "-c",
         "from backend.app.database.session import get_engine; from sqlalchemy import text; "
         "print(get_engine().connect().execute(text('SELECT DB_NAME()')).scalar_one())"],
        capture_output=True, text=True, timeout=120,
    )
    check("health.database", sql.returncode == 0 and "ProofChainAI_Staging" in sql.stdout,
          sql.stdout.strip() or sql.stderr[-200:])

    provision_tenants()
    auth_checks()
    owner, _viewer, invoice_id, suffix = tenant_and_rbac_checks()
    invoice_number = f"INV-STG-{suffix}"
    invoice_status_checks(owner, invoice_id, suffix)
    document_id, file_path = document_and_rag_checks(owner, invoice_id, invoice_number)
    mcp_and_langgraph_checks(owner, invoice_number)
    persistence_restart_checks(document_id, file_path, invoice_number)
    frontend_checks()
    rate_limit_check()
    container_health_check()
    logs_and_secrets_check()

    output = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "checks": checks,
        "total": len(checks),
        "passed": sum(1 for c in checks if c["passed"]),
        "failed": failures,
    }
    evidence_dir = ROOT / "reports" / "final-production-readiness" / "evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    (evidence_dir / "staging_verification.json").write_text(
        json.dumps(output, indent=2), encoding="utf-8"
    )
    print(json.dumps({"total": output["total"], "passed": output["passed"], "failed": failures}, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
