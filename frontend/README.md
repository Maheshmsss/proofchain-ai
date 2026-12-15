# ProofChain AI Frontend

A vanilla HTML/CSS/JavaScript enterprise-style frontend starter for the ProofChain AI FastAPI backend.

## Run

From the project root, start FastAPI in one terminal:

```powershell
python -m uvicorn backend.main:app --reload
```

In a second terminal:

```powershell
cd frontend
python -m http.server 5500
```

Open http://127.0.0.1:5500

## API configuration

The API base URL is configured in `js/config.js`:

```js
export const API_BASE_URL = window.PROOFCHAIN_API_URL || "https://127.0.0.1:8000";
```

The backend must allow the frontend origin `http://127.0.0.1:5500` through CORS. If not already configured, add that origin to the FastAPI CORS middleware.

## Implemented in this starter

- Responsive application shell and navigation.
- Overview page attempts to read `/reports/summary` and `/invoices/`.
- Evidence Graph reads `/evidence-graph/visualization`.
- Other business pages are clearly marked as foundations pending API-specific integration.
- API errors are displayed; no mock business figures are presented as real.

## Notes

Chart.js is included for the next dashboard chart iteration. Cytoscape.js is used for the interactive Evidence Graph. External font/icon/chart/graph CDNs require internet access.
