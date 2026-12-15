import { api } from "../services/api.js";
import { canCreate, canMutate } from "../services/auth.js";

const esc = (v) =>
  String(v ?? "—").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[c]));

async function openAuthenticatedPreview(documentId) {
  const blob = await api.fetchBlob(`/documents/${documentId}/preview`);
  const url = URL.createObjectURL(blob);
  window.open(url, "_blank", "noopener,noreferrer");
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

export async function renderAIIntelligence(root) {
  const allowCreate = canCreate();
  const allowAdmin = canMutate();

  root.innerHTML = `
    <div class="page-heading">
      <div>
        <div class="eyebrow">INTELLIGENCE / PHASE 5 AI</div>
        <h1>AI Evidence Intelligence</h1>
        <p>Search organization evidence with grounded citations, inspect AI summaries, and review detected inconsistencies.</p>
      </div>
    </div>

    <section class="panel" style="margin-bottom:16px">
      <div class="panel-header">
        <div>
          <div class="panel-title">RAG Evidence Search</div>
          <div class="panel-subtitle">Answers are strictly grounded in your organization's indexed documents.</div>
        </div>
      </div>
      <form id="ragSearchForm" class="form-grid">
        <label style="grid-column:1/-1">Ask a question about uploaded evidence
          <input name="question" type="text" minlength="2" maxlength="1000" placeholder="e.g., What is the total amount on Invoice INV-100?" required>
        </label>
        <label>Top K chunks<input name="top_k" type="number" min="1" max="20" value="5"></label>
        <label>Filter by Document ID (optional)<input name="document_id" type="number" min="1"></label>
        <div class="form-actions"><button class="btn btn-primary" type="submit">Search Evidence</button></div>
      </form>
      <div id="ragResult" style="padding:0 18px 18px"></div>
    </section>

    <div class="dashboard-grid">
      <section class="panel">
        <div class="panel-header">
          <div>
            <div class="panel-title">Anomaly Detection & Review</div>
            <div class="panel-subtitle">Deterministic inconsistency checks requiring human review.</div>
          </div>
          ${allowCreate ? `<button class="btn btn-primary btn-sm" id="runAnomalyScanBtn" type="button">Run Scan</button>` : ""}
        </div>
        <div class="toolbar" style="padding:0 18px">
          <select class="filter-select" id="anomalyStatusFilter">
            <option value="">All statuses</option>
            <option value="open">Open</option>
            <option value="resolved">Resolved</option>
            <option value="dismissed">Dismissed</option>
          </select>
          <select class="filter-select" id="anomalySeverityFilter">
            <option value="">All severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
          <button class="btn btn-secondary btn-sm" id="refreshAnomaliesBtn" type="button">Refresh</button>
        </div>
        <div class="table-wrap" id="anomalyTable">Loading findings…</div>
      </section>

      <section class="panel">
        <div class="panel-header">
          <div>
            <div class="panel-title">AI Summaries</div>
            <div class="panel-subtitle">Generated summaries remain drafts until confirmed by an authorized user.</div>
          </div>
          <button class="btn btn-secondary btn-sm" id="refreshSummariesBtn" type="button">Refresh</button>
        </div>
        <div class="activity-list" id="summaryList">Loading summaries…</div>
      </section>
    </div>

    ${allowAdmin ? `
    <section class="panel" style="margin-top:16px">
      <div class="panel-header">
        <div>
          <div class="panel-title">AI Evaluation Framework (Admin / Owner)</div>
          <div class="panel-subtitle">Synthetic evaluation dataset metrics for extraction, OCR, RAG, and anomalies.</div>
        </div>
        <button class="btn btn-primary btn-sm" id="runEvalBtn" type="button">Run Evaluation</button>
      </div>
      <div id="evalOutput" style="padding:0 18px 18px">Loading evaluation runs…</div>
    </section>` : ""}
  `;

  // 1. RAG Search
  const ragForm = root.querySelector("#ragSearchForm");
  const ragResult = root.querySelector("#ragResult");
  ragForm.onsubmit = async (event) => {
    event.preventDefault();
    ragResult.innerHTML = `<p class="panel-subtitle">Searching organization evidence…</p>`;
    const payload = {
      question: ragForm.elements.question.value.trim(),
      top_k: Number(ragForm.elements.top_k.value || 5),
    };
    const docIdRaw = ragForm.elements.document_id.value.trim();
    if (docIdRaw) payload.document_id = Number(docIdRaw);

    try {
      const res = await api.post("/ai/search/query", payload);
      const citationsHtml = (res.citations || []).length
        ? `<div style="margin-top:10px"><strong>Citations (${res.citations.length})</strong><ul style="margin:6px 0 0;padding-left:18px">${res.citations.map((c) => `<li style="margin-bottom:6px"><strong>${esc(c.document_name)}</strong> (doc #${esc(c.document_id)}, p.${esc(c.page_number ?? 1)}, score: ${esc(c.similarity_score)}) — "${esc(c.excerpt)}" <button class="btn btn-secondary btn-sm" type="button" data-rag-preview="${esc(c.document_id)}">Preview</button></li>`).join("")}</ul></div>`
        : `<p class="panel-subtitle" style="margin-top:8px">No matching evidence citations returned.</p>`;
      ragResult.innerHTML = `
        <div class="detail-card" style="background:#f8fafc;border:1px solid var(--border);border-radius:10px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
            <span class="status ${res.grounded ? "verified" : "pending"}">${res.grounded ? "Evidence-grounded" : "Insufficient evidence"}</span>
            <small class="panel-subtitle">Model: ${esc(res.model_name)}</small>
          </div>
          <p style="margin:0;white-space:pre-wrap">${esc(res.answer)}</p>
          ${citationsHtml}
        </div>`;
    } catch (error) {
      ragResult.innerHTML = `<div class="empty-state"><h3>Search failed</h3><p>${esc(error.message)}</p></div>`;
    }
  };

  ragResult.addEventListener("click", async (event) => {
    const btn = event.target.closest("[data-rag-preview]");
    if (!btn) return;
    try {
      await openAuthenticatedPreview(btn.dataset.ragPreview);
    } catch (error) {
      window.alert(`Preview failed: ${error.message}`);
    }
  });

  // 2. Anomalies
  const loadAnomalies = async () => {
    const target = root.querySelector("#anomalyTable");
    const status = root.querySelector("#anomalyStatusFilter").value;
    const severity = root.querySelector("#anomalySeverityFilter").value;
    const params = new URLSearchParams();
    if (status) params.set("status", status);
    if (severity) params.set("severity", severity);
    const qs = params.toString() ? `?${params.toString()}` : "";
    try {
      const rows = await api.get(`/ai/anomalies/${qs}`);
      if (!rows.length) {
        target.innerHTML = `<div class="empty-state"><h3>No anomaly findings</h3><p>Run a scan to inspect current records and evidence.</p></div>`;
        return;
      }
      target.innerHTML = `<table><thead><tr><th>Severity</th><th>Finding</th><th>Status</th>${allowAdmin ? "<th>Review</th>" : ""}</tr></thead><tbody>${rows.map((row) => `
        <tr>
          <td><span class="status ${row.severity === "critical" || row.severity === "high" ? "overdue" : "pending"}">${esc(row.severity)}</span></td>
          <td><strong>${esc(row.title)}</strong><span class="secondary-cell">${esc(row.explanation)}</span></td>
          <td><span class="status ${row.status === "resolved" ? "paid" : row.status === "dismissed" ? "review" : "pending"}">${esc(row.status)}</span></td>
          ${allowAdmin ? `<td><button class="btn btn-secondary btn-sm" data-anom-review="resolved" data-anom-id="${esc(row.id)}">Resolve</button> <button class="btn btn-secondary btn-sm" data-anom-review="dismissed" data-anom-id="${esc(row.id)}">Dismiss</button></td>` : ""}
        </tr>`).join("")}</tbody></table>`;
    } catch (error) {
      target.innerHTML = `<div class="empty-state"><h3>Could not load anomalies</h3><p>${esc(error.message)}</p></div>`;
    }
  };

  root.querySelector("#refreshAnomaliesBtn").onclick = loadAnomalies;
  root.querySelector("#anomalyStatusFilter").onchange = loadAnomalies;
  root.querySelector("#anomalySeverityFilter").onchange = loadAnomalies;
  root.querySelector("#runAnomalyScanBtn")?.addEventListener("click", async () => {
    try {
      await api.post("/ai/anomalies/scan", { include_evidence_checks: true });
      await loadAnomalies();
    } catch (error) {
      window.alert(`Scan failed: ${error.message}`);
    }
  });
  root.querySelector("#anomalyTable").addEventListener("click", async (event) => {
    const btn = event.target.closest("[data-anom-review]");
    if (!btn) return;
    try {
      await api.patch(`/ai/anomalies/${btn.dataset.anomId}/review`, {
        status: btn.dataset.anomReview,
      });
      await loadAnomalies();
    } catch (error) {
      window.alert(`Review failed: ${error.message}`);
    }
  });

  // 3. Summaries
  const loadSummaries = async () => {
    const target = root.querySelector("#summaryList");
    try {
      const rows = await api.get("/ai/summaries/");
      if (!rows.length) {
        target.innerHTML = `<p class="panel-subtitle">No summaries generated yet. Generate one from Documents or Investigations.</p>`;
        return;
      }
      target.innerHTML = rows.slice(0, 8).map((s) => `
        <div class="activity-item">
          <div class="activity-copy">
            <strong>${esc(s.summary_type)} #${esc(s.id)} · ${esc(s.approval_status)}</strong>
            <p style="margin:4px 0;font-size:11px;white-space:pre-wrap">${esc(s.summary_text)}</p>
            <small>Model: ${esc(s.model_name)} · Prompt: ${esc(s.prompt_version)}</small>
            ${allowAdmin && s.approval_status !== "confirmed" ? `<div style="margin-top:6px"><button class="btn btn-secondary btn-sm" data-sum-approve="true" data-sum-id="${esc(s.id)}">Confirm</button> <button class="btn btn-secondary btn-sm" data-sum-approve="false" data-sum-id="${esc(s.id)}">Reject</button></div>` : ""}
          </div>
        </div>`).join("");
    } catch (error) {
      target.innerHTML = `<p class="panel-subtitle">${esc(error.message)}</p>`;
    }
  };
  root.querySelector("#refreshSummariesBtn").onclick = loadSummaries;
  root.querySelector("#summaryList").addEventListener("click", async (event) => {
    const btn = event.target.closest("[data-sum-id]");
    if (!btn) return;
    try {
      await api.patch(`/ai/summaries/${btn.dataset.sumId}/review`, {
        approve: btn.dataset.sumApprove === "true",
      });
      await loadSummaries();
    } catch (error) {
      window.alert(`Review failed: ${error.message}`);
    }
  });

  // 4. Evaluation (Admin/Owner)
  const loadEvaluations = async () => {
    const target = root.querySelector("#evalOutput");
    if (!target) return;
    try {
      const runs = await api.get("/ai/evaluation/runs");
      if (!runs.length) {
        target.innerHTML = `<p class="panel-subtitle">No evaluation runs recorded yet. Click "Run Evaluation" to measure baseline metrics.</p>`;
        return;
      }
      const latest = runs[0];
      target.innerHTML = `
        <div class="detail-row"><span>Dataset version</span><strong>${esc(latest.dataset_version)}</strong></div>
        <div class="detail-row"><span>Embedding model</span><strong>${esc(latest.embedding_model)}</strong></div>
        <div class="detail-row"><span>Structured Extraction F1</span><strong>${esc(latest.metrics?.structured_extraction?.f1)}</strong></div>
        <div class="detail-row"><span>RAG MRR / Precision@K</span><strong>${esc(latest.metrics?.rag_retrieval?.mrr)} / ${esc(latest.metrics?.rag_retrieval?.precision_at_k)}</strong></div>
        <div class="detail-row"><span>RAG Faithfulness / Unsupported Claim Rate</span><strong>${esc(latest.metrics?.rag_generation?.faithfulness)} / ${esc(latest.metrics?.rag_generation?.unsupported_claim_rate)}</strong></div>
        <div class="detail-row"><span>Anomaly Precision / Recall</span><strong>${esc(latest.metrics?.anomaly_detection?.precision)} / ${esc(latest.metrics?.anomaly_detection?.recall)}</strong></div>
      `;
    } catch (error) {
      target.innerHTML = `<p class="panel-subtitle">${esc(error.message)}</p>`;
    }
  };
  root.querySelector("#runEvalBtn")?.addEventListener("click", async () => {
    try {
      await api.post("/ai/evaluation/run", { top_k: 3 });
      await loadEvaluations();
    } catch (error) {
      window.alert(`Evaluation failed: ${error.message}`);
    }
  });

  await Promise.all([loadAnomalies(), loadSummaries(), loadEvaluations()]);
}
