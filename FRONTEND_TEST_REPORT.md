# FRONTEND TEST REPORT — PROOFCHAIN AI

- **Date:** 2026-12-12
- **Stack:** vanilla ES modules + static HTML/CSS (no framework, no build step)
- **Served with:** `python -m http.server 5500` from `frontend/`
- **API base:** `http://127.0.0.1:8000` (`frontend/js/config.js`, overridable via `window.PROOFCHAIN_API_URL`)
- **Syntax checks:** **11/11 modules pass `node --check`** (Node v26.5.0)
- **Verdict:** functional and honest. One deployment-level defect (session restore across reload with a cross-site API) and no static security headers on the dev server. No uncaught JavaScript errors were observed.

---

## 1. Static verification

```powershell
Get-ChildItem frontend\js -Recurse -Filter *.js | ForEach-Object { node --check $_.FullName }
```

| Module | Purpose | `node --check` |
| --- | --- | --- |
| `js/app.js` | Router, page registry, auth gate | PASS |
| `js/config.js` | `API_BASE_URL`, `DEMO_MODE=false` | PASS |
| `js/components/sidebar.js` | Navigation | PASS |
| `js/components/header.js` | Page title/header | PASS |
| `js/pages/overview.js` | Dashboard KPIs + recent activity | PASS |
| `js/pages/data-pages.js` | Customers/invoices/POs/payments/deliveries/documents/investigations/reports/audit/settings | PASS |
| `js/pages/ai-pages.js` | AI intelligence (extraction, RAG, summaries, anomalies, evaluation) | PASS |
| `js/pages/evidence-graph.js` | Relationship graph view | PASS |
| `js/pages/placeholder.js` | Placeholder renderer | PASS |
| `js/services/api.js` | Fetch wrapper, refresh-on-401, error mapping | PASS |
| `js/services/auth.js` | Session store, role helpers | PASS |

## 2. Browser end-to-end exercise

Browser tab: `tab_1c71d3db-466a-4314-a641-6489648f55c5` (in-app browser), against the live backend and test DB.

| Flow | Result |
| --- | --- |
| Register new organization “Predeploy E2E Org” | PASS (org 118) |
| Login as owner | PASS |
| Dashboard KPIs load from `/reports/summary` | PASS |
| Create customer “Acme Steel Logistics” | PASS (id 97) |
| Create purchase order `PO-E2E-1001` | PASS (id 61); invalid customer id correctly surfaced as `404` |
| Create invoice `INV-E2E-2001` | PASS (id 52) |
| Upload `e2e_artifacts/e2e_invoice.pdf` | PASS (document id 1) |
| Extract document (`Extract`) | PASS — “Extraction finished (1 page(s))” |
| Index for RAG | PASS — “Indexed 1 chunk(s)” |
| Ask RAG question | PASS — grounded answer with citation |
| Run AI evaluation | PASS — `POST /ai/evaluation/run` 200, metrics stored |
| Audit logs page | PASS — rows rendered |
| Settings page | PASS — shows signed-in user and live `/health` + `/ready` |
| Evidence graph page | PASS — renders empty relationship set honestly |
| Logout / logout-all | PASS (API-level verified; UI returns to gate) |

## 3. Console output during the E2E run

Only expected entries were produced:

| Entry | Explanation |
| --- | --- |
| `401 /auth/refresh` on first load | No session yet; expected probe by the API client |
| `404 /purchase-orders/` | Deliberate invalid-customer experiment in the PO form |
| `503 /ai/anomalies/scan` | Pre-migration state; UI displayed the migration-required message instead of fake data |

No uncaught exceptions, no broken module imports, no CORS errors after the backend allowed `http://127.0.0.1:5500`.

## 4. Correct behaviour confirmed

- **Honest degradation:** `DEMO_MODE = false`; API failures are shown. The 503 anomaly response was surfaced verbatim rather than replaced with placeholder data.
- **HTML escaping:** list/detail renderers escape values (`esc`/`safe`) before insertion; `file_path`, `extracted_text`, `extracted_data` are filtered out of generic tables.
- **Role-aware UI:** `canCreate()` / `canMutate()` hide write controls for viewers; the API still enforces RBAC (UI is not the control).
- **API error mapping:** `403` becomes “Permission denied: …”; refresh-on-401 retries once and redirects to the gate if refresh fails.
- **Money formatting:** `Intl.NumberFormat("en-IN", { currency: "INR" })`, maximum fraction digits 0 on the dashboard.

## 5. Findings

### F-1 — Session is lost on page reload in the dev topology (MEDIUM, deployment)

Frontend `http://127.0.0.1:5500` and API `http://127.0.0.1:8000` are different **sites**. The refresh cookie is `SameSite=lax` (`Path=/auth`), so the browser does not send it on the cross-site XHR, and reload lands on the login gate (`401 /auth/refresh` observed).

**Fix options (in order of preference):**

1. Serve SPA and API from the same site behind one reverse proxy (e.g. `https://app.example.com/` + `/api`). No cookie change needed.
2. If cross-site is unavoidable: `PROOFCHAIN_COOKIE_SAMESITE=none` **and** `PROOFCHAIN_COOKIE_SECURE=true` over HTTPS.

### F-2 — Static dev server sends no security headers (LOW/MEDIUM)

`python -m http.server` sends no CSP, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy` or HSTS. The API sets these for its own responses, but the HTML/JS origin is unprotected. Production must use a hardened server/reverse proxy.

### F-3 — No pagination or server-side search in list pages (MEDIUM, scalability)

The frontend has a client-side “Search loaded records” filter, but the APIs return all rows. Large tenants will load the full dataset. Track with backend finding S-2.

### F-4 — `file_path` is returned by the API even though the UI hides it (LOW)

The frontend filters `file_path` from tables, but the value is still in the JSON. See security finding S-1; fix belongs in the backend response schema.

### F-5 — Evidence graph has no seed data in the E2E dataset (informational)

`GET /evidence-graph/relationships/search` returned `{"status":"success","total_relationships":0,"relationships":[]}`. The page renders the empty state correctly; relationship creation was not exercised end-to-end.

## 6. Accessibility and UX observations (non-blocking)

- Forms use labels and `required` attributes; the auth gate has a visible tablist (Sign in / Create organization).
- Error banners are `role="alert"`-style containers (observed as `[alert]` in the accessibility tree).
- Keyboard navigation was not exhaustively tested.
- No dark mode / theme toggle requirement was specified.

## 7. Frontend test coverage recommendation

1. Add a Playwright (or similar) smoke suite for login → dashboard → create customer → upload → logout.
2. Add a test asserting reload preserves the session under the production same-site topology.
3. Add a CSP to the production static host and test it does not break module imports.
4. Add pagination controls once backend pagination exists.

**Conclusion:** the frontend correctly implements the documented flows, displays real API errors, and escaped user data in the exercised paths. It is usable for a pilot; the reload/session issue and missing static security headers must be resolved for production.
