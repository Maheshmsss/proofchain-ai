# MCP VERIFICATION REPORT — PROOFCHAIN AI

- **Date:** 2026-12-12
- **Server:** ProofChain AI MCP (`proofchain-ai`, v1.0.0), FastMCP 4.2.8, `mcp` 2.3.0
- **Transport:** streamable HTTP on `http://127.0.0.1:8765`, endpoint `POST /mcp`
- **Auth:** enabled (`MCP_AUTH_ENABLED=true`), JWT bearer
- **Probe:** 12 live checks (11 pass, 1 flagged as safe-denial wording — see §5)
- **Verdict:** **PASS** for authentication, RBAC, tenant binding, error masking, and audit logging. No unauthorized tool execution was achieved.

---

## 1. Startup and health

```powershell
$env:PROOFCHAIN_DB_NAME='ProofChainAI_Test'
$env:PROOFCHAIN_DB_SERVER='localhost'
$env:MCP_AUTH_ENABLED='true'
.\venv\Scripts\python.exe -m backend.app.mcp.server --transport http
```

Observed:

```text
Starting MCP server 'proofchain-ai' with transport 'http' on http://127.0.0.1:8765/mcp
Uvicorn running on http://127.0.0.1:8765
GET /health -> 200
```

```json
{"status":"ok","service":"proofchain-mcp","server_name":"proofchain-ai","auth_enabled":true}
```

The `--help` / module entry point also works, and `docker-compose.mcp.yml` exists for container deployment.

## 2. Transport and protocol behaviour

| Check | Result |
| --- | --- |
| `POST /mcp/` (trailing slash) | `307` redirect to `/mcp` |
| `POST /mcp` with no `Authorization` | **401** |
| `POST /mcp` with invalid token | **401** (`Auth error returned: invalid_token (status=401)`) |
| `POST /mcp` with valid owner JWT | **200** + `mcp-session-id` |
| `initialize` then `tools/list` | **30 tools** |
| Required headers | `Accept: application/json, text/event-stream`; `mcp-session-id` after initialize |

The health endpoint is intentionally unauthenticated and exposes only service name/status/auth flag.

## 3. Tool inventory

**30 tools** registered, spanning:

- Customers, invoices, purchase orders, deliveries, payments (list/get/create/update where role permits)
- Documents (list/get/extract/status) — document tools **strip `file_path`**
- Evidence graph / relationships
- RAG (`search_evidence_rag`, index)
- AI summaries, anomalies, evaluation results
- Reconciliation / missing proof
- Audit logs

Tool schemas reject unknown arguments (Pydantic `ValidationError`).

## 4. Authentication and RBAC matrix (live)

| Actor | Tool | Result |
| --- | --- | --- |
| anonymous | `initialize` | `401` |
| invalid token | `initialize` | `401` |
| owner (org 118) | `list_customers` | **200**, org 118 data only (`total=1`) |
| owner | `list_invoices` | **200**, org 118 only |
| viewer (org 118) | `list_invoices` | **200** (read allowed) |
| viewer | `get_invoice_details` | **200**, tenant-scoped |
| viewer | `search_evidence_rag` | **denied** — `Role 'viewer' is not authorized for 'search_evidence_rag'.` |
| viewer | `get_ai_evaluation_results` | **denied** — `Role 'viewer' is not authorized for 'get_ai_evaluation_results'.` |
| owner | spoofed `organization_id` argument | **denied** — generic safe error; server log records `ValidationError` |

**Verified:** RBAC is enforced server-side per tool, not just in the UI; viewers retain read-only access; analyst/admin-only tools reject viewer tokens with an explicit role message.

## 5. Cross-tenant / argument-spoofing check

The probe sent `list_customers` with an extra `organization_id` argument belonging to another tenant. Result:

```json
{"content":[{"text":"MCP operation failed safely; see server logs.","type":"text"}],"isError":true}
```

Server log:

```text
WARNING Invalid arguments for tool 'list_customers':
        {'error_count': 1, 'error_types': ['unexpected_keyword_argument']}
{"tool_name":"list_customers","decision":"error","success":false,"error_category":"ValidationError"}
```

This is **safe**: the tool schema does not accept an organization argument, so FastMCP rejects the call before it reaches business logic. The middleware’s explicit cross-org guard is therefore a second layer rather than the trigger. The probe labelled this “FAIL” only because it expected the named guard message; the security outcome (no cross-tenant data returned) is correct.

**Residual:** the generic error text hides the reason from the caller (good for information disclosure) but makes operator diagnosis rely on server logs. That is intentional (`mask_error_details=True`).

## 6. Audit logging

Every tool call produced an audit record with:

- `user_id`, `actor`, `organization_id`
- `tool_name`, `operation`
- `decision` (`allow` / `deny` / `error`)
- `success`, `duration_ms`, `error_category`

Examples captured:

```text
owner  list_customers            allow  success 46.09 ms
owner  list_customers            error  ValidationError 18.38 ms
viewer search_evidence_rag       deny   MCPAuthorizationError 5.28 ms
viewer get_ai_evaluation_results deny   MCPAuthorizationError 4.03 ms
viewer list_invoices             allow  success 44.97 ms
viewer get_invoice_details       allow  success 41.48 ms
```

Rows are written to `audit_logs` as `MCP_TOOL_CALL` and are visible through the REST audit endpoint. **Verified** in the database/audit API.

## 7. Tenant isolation through MCP

- Owner from org 118 saw only org 118 customers/invoices/documents.
- A second organization’s token (isolation probe) saw none of org 118’s records.
- Document tools omit `file_path`; `test_phase6_mcp.py` asserts both list and detail responses exclude it.
- No MCP tool exposes a raw SQL or filesystem primitive.

## 8. Error masking and robustness

- `mask_error_details=True` on the server; callers get “MCP operation failed safely; see server logs.”
- Invalid arguments produce a structured `isError: true` result, not a stack trace.
- Token revocation is honoured: after `/auth/logout-all`, the MCP call with the old token returned `401`.
- LangGraph MCP client resilience is covered by `test_phase6_mcp.py::test_phase6_langgraph_mcp_client_discovery_execution_and_resilience`.

## 9. Production-mode guard

Subprocess check under `PROOFCHAIN_ENV=production` with `MCP_AUTH_ENABLED=false`:

```text
RuntimeError: MCP authentication cannot be disabled in production.
```

**Verified:** the server refuses to start unauthenticated in production.

## 10. Findings and limitations

| # | Item | Severity | Note |
| --- | --- | --- | --- |
| M-1 | Spoofed-org rejection surfaces as a schema `ValidationError`, not the named cross-org guard | Info | Secure outcome; audit category is accurate |
| M-2 | Trailing-slash `/mcp/` returns `307` | Low | Clients must use `/mcp`; document it |
| M-3 | No live Redis → no multi-worker revocation test for MCP | Medium | Same blocker as the REST app |
| M-4 | `fastmcp` auto-update banner appears in logs | Info | Disable update checks in production logs |
| M-5 | MCP tools are not paginated? | Checked | They accept `limit`/`offset` (default 50) — better than REST lists |
| M-6 | Docker image not built/run during this audit | Info | `docker-compose.mcp.yml` reviewed only |

## 11. Conclusion

The MCP server is production-shaped: authenticated transport, 30 tenant-scoped tools, role-based allow/deny, argument-schema hardening, error masking, and per-call audit. No cross-tenant read or unauthorized write was achieved. Remaining gaps are environmental (Redis, container build) rather than MCP-specific defects. **MCP verification: PASS.**
