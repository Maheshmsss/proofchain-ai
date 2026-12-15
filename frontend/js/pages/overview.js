
import { api } from "../services/api.js";
import { canCreate } from "../services/auth.js";

const money = value =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0
  }).format(Number(value || 0));

const safe = value =>
  String(value ?? "—").replace(/[&<>"']/g, c => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  }[c]));

export async function renderOverview(root) {
  root.innerHTML = `
    <div class="page-heading">
      <div>
        <div class="eyebrow">WORKSPACE OVERVIEW</div>
        <h1>Good to see you again</h1>
        <p>Here's a snapshot of your payment and evidence workspace.</p>
      </div>
      <div class="heading-actions">
        <button class="btn btn-secondary" id="refreshDashboard">
          <i class="icon icon-refresh-cw"></i> Refresh
        </button>
        ${canCreate() ? `<button class="btn btn-primary" id="uploadShortcut">
          <i class="icon icon-plus"></i> Add evidence
        </button>` : ""}
      </div>
    </div>

    <div class="stats-grid" id="statsGrid">
      ${[1, 2, 3, 4].map(() => `
        <div class="stat-card">
          <div class="skeleton" style="width:55%"></div>
          <div class="skeleton" style="width:42%;height:27px;margin:15px 0"></div>
          <div class="skeleton" style="width:70%"></div>
        </div>
      `).join("")}
    </div>

    <div class="dashboard-grid">
      <section class="panel">
        <div class="panel-header">
          <div>
            <div class="panel-title">Outstanding payments</div>
            <div class="panel-subtitle">Payment exposure overview</div>
          </div>
          <span class="badge badge-neutral">Live data</span>
        </div>
        <div class="chart-wrap">
          <canvas id="outstandingChart" aria-label="Outstanding payments chart"></canvas>
          <div id="chartEmpty" class="empty-state" hidden>
            <i class="icon icon-chart-no-axes-combined"></i>
            <h3>No chart data available</h3>
            <p>Connect invoice and payment data to populate this chart.</p>
          </div>
        </div>
      </section>

      <section class="panel">
        <div class="panel-header">
          <div>
            <div class="panel-title">Evidence readiness</div>
            <div class="panel-subtitle">Stored documents and relationship review states</div>
          </div>
        </div>
        <div class="activity-list" id="evidenceSummary"><p class="panel-subtitle">Loading evidence status…</p></div>
        <div class="panel-header"><div><div class="panel-title">Recent investigations</div><div class="panel-subtitle">Invoice payment exposure</div></div></div>
        <div class="activity-list" id="recentInvestigations"><p class="panel-subtitle">Loading investigations…</p></div>
      </section>
    </div>

    <section class="panel table-panel">
      <div class="panel-header">
        <div>
          <div class="panel-title">Recent invoices</div>
          <div class="panel-subtitle">Latest invoice records from your workspace</div>
        </div>
        <a class="table-link" href="#invoices" data-page="invoices">
          View all <i class="icon icon-arrow-up-right"></i>
        </a>
      </div>
      <div class="table-wrap" id="recentInvoices">
        <div class="empty-state">
          <div class="skeleton" style="width:80%;margin:auto"></div>
        </div>
      </div>
    </section>

    <div class="alert-card">
      <span class="alert-symbol">
        <i class="icon icon-sparkles"></i>
      </span>
      <div class="alert-copy">
        <strong>Evidence-led payment decisions</strong>
        <small>
          Review document matches and missing proof before taking action.
          Suggested matches are not verified until a human reviews them.
        </small>
      </div>
      <a class="btn btn-secondary btn-sm" href="#evidence-graph" data-page="evidence-graph">
        Open Evidence Graph
      </a>
    </div>
  `;

  root.querySelector("#refreshDashboard").onclick = () => renderOverview(root);

  const uploadShortcut = root.querySelector("#uploadShortcut");
  if (uploadShortcut) {
    uploadShortcut.onclick = () => {
      location.hash = "#documents";
    };
  }

  await loadSummary(root);
  await Promise.all([loadInvoices(root), loadEvidenceAndInvestigations(root)]);
}

async function loadSummary(root) {
  const grid = root.querySelector("#statsGrid");

  if (!grid) {
    console.error("Dashboard element #statsGrid was not found.");
    return;
  }

  try {
    const data = await api.get("/reports/summary");

    const labels = {
      total_customers: "Customers",
      total_invoices: "Invoices",
      total_invoice_amount: "Invoice amount",
      total_payments_received: "Payments received",
      total_outstanding_amount: "Outstanding amount",
      overdue_invoices: "Overdue invoices"
    };
    const wanted = Object.entries(labels).filter(([key]) => Number.isFinite(Number(data?.[key]))).map(([key,label])=>[label,data[key],key]);

    if (!wanted.length) {
      throw new Error(
        "Summary response does not contain recognized numeric KPI fields."
      );
    }

    const icons = ["users", "file-text", "receipt", "wallet", "landmark", "clock-alert"];
    const colors = ["blue", "teal", "amber", "teal", "blue", "rose"];

    grid.innerHTML = wanted.map(([label, value, key], i) => `
      <article class="stat-card">
        <div class="stat-top">
          <span>${safe(label)}</span>
          <span class="stat-icon ${colors[i]}">
            <i class="icon icon-${icons[i]}"></i>
          </span>
        </div>
        <div class="stat-value">
            ${/amount|payment/i.test(key)
            ? money(value)
            : Number(value).toLocaleString("en-IN")}
        </div>
        <div class="stat-foot">From backend summary</div>
      </article>
    `).join("");

    const chart = root.querySelector("#outstandingChart");
    if (chart && window.Chart) {
      if (chart._proofchainChart) chart._proofchainChart.destroy();
      chart._proofchainChart = new window.Chart(chart, {
        type: "bar",
        data: { labels: ["Invoiced", "Received", "Outstanding"], datasets: [{
          label: "Amount (INR)",
          data: [data.total_invoice_amount || 0, data.total_payments_received || 0, data.total_outstanding_amount || 0],
          backgroundColor: ["#2563eb", "#14b8a6", "#f59e0b"], borderRadius: 6
        }] },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { callback: value => money(value) } } } }
      });
    }

  } catch (error) {
    console.error("Dashboard summary error:", error);

    grid.innerHTML = `
      <div class="stat-card" style="grid-column:1/-1">
        <strong>Dashboard summary unavailable</strong>
        <p class="stat-foot">${safe(error.message)}</p>
      </div>
    `;
  }
}

async function loadInvoices(root) {
  const target = root.querySelector("#recentInvoices");

  if (!target) {
    console.error(
      "Dashboard element #recentInvoices was not found inside the dashboard root.",
      root
    );
    return;
  }

  try {
    const data = await api.get("/invoices/");

    const rows = Array.isArray(data)
      ? data
      : (data?.items || data?.invoices || []);
    rows.sort((a,b)=>Number(b.id||0)-Number(a.id||0));

    if (!rows.length) {
      target.innerHTML = `
        <div class="empty-state">
          <i class="icon icon-file-text"></i>
          <h3>No invoices yet</h3>
          <p>When invoices are added, they will appear here.</p>
        </div>
      `;
      return;
    }

    const keys = Object.keys(rows[0]);

    const pick = (...names) => names.find(name => keys.includes(name));

    const idKey = pick("id");
    const numKey = pick("invoice_number", "invoice_no");
    const dateKey = pick("invoice_date", "date");
    const amountKey = pick("total_amount", "amount");
    const statusKey = pick("status", "payment_status");

    target.innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Invoice</th>
            <th>Date</th>
            <th>Amount</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          ${rows.slice(0, 6).map(row => `
            <tr>
              <td class="primary-cell">
                ${safe(
                  (numKey ? row[numKey] : null) ??
                  (idKey ? `Invoice #${row[idKey]}` : "Invoice")
                )}
              </td>
              <td>${safe(dateKey ? row[dateKey] : null)}</td>
              <td class="amount">
                ${money(amountKey ? row[amountKey] : 0)}
              </td>
              <td>
                <span class="status ${
                  String(statusKey ? row[statusKey] : "pending").toLowerCase() === "paid"
                    ? "paid"
                    : "pending"
                }">
                  ${safe(statusKey ? row[statusKey] : "Status unavailable")}
                </span>
              </td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;

  } catch (error) {
    console.error("Invoice loading error:", error);

    target.innerHTML = `
      <div class="empty-state">
        <i class="icon icon-cloud-off"></i>
        <h3>Could not load invoices</h3>
        <p>${safe(error.message)}</p>
      </div>
    `;
  }
}

async function loadEvidenceAndInvestigations(root) {
  const evidenceTarget=root.querySelector("#evidenceSummary"), investigationTarget=root.querySelector("#recentInvestigations");
  const [documentsResult, relationshipsResult, investigationsResult]=await Promise.allSettled([
    api.get("/documents/"), api.get("/evidence-graph/relationships/search"), api.get("/investigations/")
  ]);
  if(documentsResult.status==="fulfilled" && relationshipsResult.status==="fulfilled") {
    const docs=documentsResult.value||[], rels=relationshipsResult.value?.relationships||[];
    const verified=rels.filter(row=>row.verification_status==="verified").length, pending=rels.filter(row=>row.verification_status==="pending").length, rejected=rels.filter(row=>row.verification_status==="rejected").length;
    evidenceTarget.innerHTML=`<div class="activity-item"><div class="activity-copy"><strong>${docs.length} stored documents</strong><small>Uploaded evidence records</small></div></div><div class="activity-item"><div class="activity-copy"><strong>${verified} verified relationships</strong><small>Reviewed by a human</small></div></div><div class="activity-item"><div class="activity-copy"><strong>${pending} pending · ${rejected} rejected</strong><small>Suggestions remain unverified until reviewed</small></div></div>`;
  } else evidenceTarget.innerHTML=`<p class="panel-subtitle">Evidence status unavailable: ${safe(documentsResult.reason?.message||relationshipsResult.reason?.message)}</p>`;
  if(investigationsResult.status==="fulfilled") {
    const rows=[...(investigationsResult.value||[])].sort((a,b)=>Number(b.outstanding_amount||0)-Number(a.outstanding_amount||0)).slice(0,3);
    investigationTarget.innerHTML=rows.length?rows.map(row=>`<div class="activity-item"><div class="activity-copy"><strong>${safe(row.invoice_number)} · ${money(row.outstanding_amount)}</strong><small>Invoice #${safe(row.invoice_id)} · ${safe(row.payment_status)}</small></div></div>`).join(""):`<p class="panel-subtitle">No investigations available.</p>`;
  } else investigationTarget.innerHTML=`<p class="panel-subtitle">Investigation data unavailable: ${safe(investigationsResult.reason?.message)}</p>`;
}
