# API protection matrix — Phase 4

**Generated:** 2026-12-11 from current route decorators and registrations.  
**Status:** Route authentication and SQLite tenant checks are implemented. SQL Server deployment remains blocked until the reviewed legacy ownership migration is approved and applied.

| Method | Route | Authentication | Required role | Tenant ownership | Tests |
|---|---|---|---|---|---|
| GET | `/`, `/health`, `/ready` | Public | None | N/A | Smoke |
| POST | `/auth/register`, `/auth/login` | Public | None | Creates/selects organization | Authentication/RBAC tests pass |
| POST | `/auth/refresh` | Refresh token | Member | Membership claim | Authentication tests |
| GET | `/auth/me` | Access token | Any member | Membership claim | Authentication tests |
| CRUD | `/customers/*` | Implemented | GET: all; writes: analyst/admin/owner; delete: admin/owner | New rows scoped; legacy nullable | Tenant tests pass |
| CRUD | `/invoices/*` | Implemented | GET: all; writes: analyst/admin/owner; delete: admin/owner | New rows scoped; legacy nullable | Tenant tests pass |
| CRUD | `/payments/*` | Implemented | GET: all; writes: analyst/admin/owner; delete: admin/owner | New rows scoped; legacy nullable | Tenant tests pass |
| CRUD | `/purchase-orders/*` | Implemented | GET: all; writes: analyst/admin/owner; delete: admin/owner | New rows scoped; legacy nullable | Tenant tests pass |
| CRUD | `/deliveries/*` | Implemented | GET: all; writes: analyst/admin/owner; delete: admin/owner | New rows scoped; legacy nullable | Auth protected |
| CRUD | `/documents/*` | Implemented | GET: all; upload/extract: analyst/admin/owner | New rows scoped; legacy nullable | Cross-tenant test passes |
| CRUD | `/evidence-graph/*` | Implemented | GET: all; create: analyst/admin/owner; verify: admin/owner | New rows scoped; legacy nullable | Cross-tenant test passes |
| GET | `/investigations/*` | Implemented | Any authenticated member | Organization-filtered | Auth/tenant tests |
| GET | `/reports/summary` | Implemented | Member read | Organization-filtered | Tenant test passes |
| GET | `/audit-logs/*` | Implemented | Any authenticated member | Organization-filtered | Auth protected |
| GET | `/reconciliation/*`, `/missing-proof/*` | Implemented | Any authenticated member | Organization-filtered | Auth protected |

## Gate

Protected writes derive organization identity from the token; frontend-supplied organization IDs are never authoritative. `require_business_role` enforces member reads, Analyst/Admin/Owner creates, and Admin/Owner updates, deletes, and relationship verification. Existing SQL Server rows require the reviewed migration described in [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md); live SQL Server tenant tests remain blocked by ODBC negotiation.

## Registered-route reconciliation

The current FastAPI OpenAPI document contains 39 paths. The following exact route inventory was checked against the source decorators. Grouped rows above describe the policy; this list ensures no route is omitted.

| Methods | Exact path(s) | Classification | Scope/permission |
|---|---|---|---|
| GET | `/`, `/health`, `/ready` | Public | No tenant data; `/ready` exposes only status |
| POST | `/auth/register`, `/auth/login` | Public | Creates/authenticates a membership; no client organization authority |
| POST | `/auth/refresh` | Authenticated by refresh token | Valid refresh membership required |
| GET | `/auth/me` | Authenticated | Current membership only |
| POST/GET | `/customers/` | Role-protected / tenant-scoped | POST Analyst/Admin/Owner; GET any member |
| GET/PUT/DELETE | `/customers/{customer_id}` | Role-protected / tenant-scoped | GET any member; PUT/DELETE Admin/Owner |
| POST/GET | `/invoices/` | Role-protected / tenant-scoped | POST Analyst/Admin/Owner; GET any member |
| GET/PUT/DELETE | `/invoices/{invoice_id}` | Role-protected / tenant-scoped | GET any member; PUT/DELETE Admin/Owner |
| POST/GET | `/payments/` | Role-protected / tenant-scoped | POST Analyst/Admin/Owner; GET any member |
| GET/PUT/DELETE | `/payments/{payment_id}` | Role-protected / tenant-scoped | GET any member; PUT/DELETE Admin/Owner |
| POST/GET | `/purchase-orders/` | Role-protected / tenant-scoped | POST Analyst/Admin/Owner; GET any member |
| GET/PUT/DELETE | `/purchase-orders/{po_id}` | Role-protected / tenant-scoped | GET any member; PUT/DELETE Admin/Owner |
| POST/GET | `/deliveries/` | Role-protected / tenant-scoped | POST Analyst/Admin/Owner; GET any member |
| GET/PUT/DELETE | `/deliveries/{delivery_id}` | Role-protected / tenant-scoped | GET any member; PUT/DELETE Admin/Owner |
| POST | `/documents/upload` | Role-protected / tenant-scoped | Analyst/Admin/Owner; linked invoice/PO ownership checked |
| GET | `/documents/`, `/documents/{document_id}`, `/documents/{document_id}/download`, `/documents/{document_id}/preview` | Authenticated / tenant-scoped | Organization ownership and safe upload-root path checked |
| POST | `/documents/{document_id}/extract` | Role-protected / tenant-scoped | Analyst/Admin/Owner; organization and safe path checked |
| POST/GET | `/evidence-graph/relationships` | Role-protected / tenant-scoped | POST Analyst/Admin/Owner; both evidence nodes scoped |
| PATCH | `/evidence-graph/relationships/{relationship_id}/verify` | Role-protected / tenant-scoped | Admin/Owner; relationship scoped |
| GET | `/evidence-graph/relationships/{relationship_id}/history`, `/evidence-graph/evidence/{evidence_id}/connections`, `/evidence-graph/relationships/{relationship_id}/validate`, `/evidence-graph/suggestions`, `/evidence-graph/relationships/search`, `/evidence-graph/visualization` | Authenticated / tenant-scoped | Evidence, relationships, and audit history scoped |
| GET | `/investigations/`, `/investigations/{invoice_id}` | Authenticated / tenant-scoped | Invoice and payments scoped |
| GET | `/reports/summary` | Authenticated / tenant-scoped | Financial aggregates scoped |
| GET | `/audit-logs/`, `/audit-logs/entity/{entity_type}`, `/audit-logs/{entity_type}/{entity_id}` | Authenticated / tenant-scoped | Organization filter required |
| GET | `/reconciliation/delivery-challan/{purchase_order_id}`, `/missing-proof/{purchase_order_id}` | Authenticated / tenant-scoped | Purchase order and related evidence scoped |

No bulk mutation endpoint or platform-administrator route is registered.

Authentication exception: login now requires `organization_id` when the normalized email has multiple memberships; no membership is selected arbitrarily.
