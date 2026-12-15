import { api } from "../services/api.js";
import { canMutate } from "../services/auth.js";

const esc = v => String(v ?? "—").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let graphInstance;
export async function renderEvidenceGraph(root) {
  root.innerHTML = `<div class="page-heading"><div><div class="eyebrow">INTELLIGENCE / RELATIONSHIPS</div><h1>Evidence Graph</h1><p>Explore how business documents are connected. A suggested relationship is not verified evidence.</p></div><div class="heading-actions"><select class="filter-select" id="graphStatus"><option value="">All statuses</option><option value="pending">Pending</option><option value="verified">Verified</option><option value="rejected">Rejected</option></select><button class="btn btn-secondary" id="graphRefresh"><i class="icon icon-refresh-cw"></i> Refresh</button></div></div>
  <div class="graph-layout"><section class="panel"><div class="panel-header"><div><div class="panel-title">Document relationship map</div><div class="panel-subtitle" id="graphCounts">Loading graph data...</div></div><span class="badge badge-neutral">Interactive</span></div><div class="graph-canvas"><div id="cy"></div></div></section><aside class="panel graph-side"><div class="panel-title">Graph legend</div><div class="graph-legend"><span><i></i> Pending relationship</span><span><i class="green"></i> Verified relationship</span><span><i class="red"></i> Rejected relationship</span></div><div class="panel-title">Selection details</div><div class="graph-node-detail" id="graphDetails">Select a document or relationship to inspect its details.</div><div style="margin-top:18px"><div class="panel-title">Review guidance</div><p class="panel-subtitle" style="line-height:1.7;margin-top:7px">Only a human reviewer can verify or reject a relationship. Confidence scores are heuristic signals, not probabilities.</p></div></aside></div>
  <section class="panel" style="margin-top:16px"><div class="panel-header"><div><div class="panel-title">Intelligent Relationship Suggestions</div><div class="panel-subtitle">Candidate links require authorized human approval before confirmation.</div></div><button class="btn btn-secondary btn-sm" id="refreshSuggestionsBtn" type="button">Refresh Suggestions</button></div><div class="table-wrap" id="suggestionsTable">Loading suggestions…</div></section>`;
  document.getElementById("graphRefresh").onclick = async () => { await loadGraph(); await loadSuggestions(); };
  document.getElementById("graphStatus").onchange = loadGraph;
  document.getElementById("refreshSuggestionsBtn").onclick = loadSuggestions;
  await Promise.all([loadGraph(), loadSuggestions()]);
}

async function loadSuggestions() {
  const target = document.getElementById("suggestionsTable");
  const allowReview = canMutate();
  try {
    const data = await api.get("/evidence-graph/intelligent-suggestions");
    const docSugs = data.document_suggestions || [];
    const recSugs = data.record_suggestions || [];
    if (!docSugs.length && !recSugs.length) {
      target.innerHTML = `<div class="empty-state"><h3>No pending relationship suggestions</h3><p>Upload and extract documents to discover candidate links.</p></div>`;
      return;
    }
    const docRows = docSugs.map((s) => `<tr><td>${esc(s.source_document)} ↔ ${esc(s.target_document)}</td><td>${esc(s.relationship_type)}</td><td>${esc(s.confidence_score)}</td><td>${esc(s.explanation)}</td><td>${allowReview ? `<button class="btn btn-secondary btn-sm" data-sug-action="accept" data-src="${esc(s.source_evidence_id)}" data-dst="${esc(s.target_evidence_id)}" data-type="${esc(s.relationship_type)}" data-score="${esc(s.confidence_score)}" data-exp="${esc(s.explanation)}">Accept</button> <button class="btn btn-secondary btn-sm" data-sug-action="reject" data-src="${esc(s.source_evidence_id)}" data-dst="${esc(s.target_evidence_id)}" data-type="${esc(s.relationship_type)}" data-score="${esc(s.confidence_score)}" data-exp="${esc(s.explanation)}">Reject</button>` : esc(s.status)}</td></tr>`).join("");
    const recRows = recSugs.map((r) => `<tr><td>${esc(r.document_name)} → ${esc(r.record_type)} ${esc(r.record_reference)}</td><td>record_match</td><td>${esc(r.confidence_score)}</td><td>${esc((r.matching_signals || []).join("; "))}</td><td>${esc(r.status)}</td></tr>`).join("");
    target.innerHTML = `<table><thead><tr><th>Candidate</th><th>Type</th><th>Score</th><th>Signals</th><th>Review</th></tr></thead><tbody>${docRows}${recRows}</tbody></table>`;
    target.querySelectorAll("[data-sug-action]").forEach((btn) => {
      btn.onclick = async () => {
        try {
          await api.post(`/evidence-graph/intelligent-suggestions/${btn.dataset.sugAction}`, {
            source_evidence_id: Number(btn.dataset.src),
            target_evidence_id: Number(btn.dataset.dst),
            relationship_type: btn.dataset.type,
            confidence_score: Number(btn.dataset.score),
            explanation: btn.dataset.exp,
          });
          await Promise.all([loadGraph(), loadSuggestions()]);
        } catch (error) {
          window.alert(`Action failed: ${error.message}`);
        }
      };
    });
  } catch (error) {
    target.innerHTML = `<div class="empty-state"><h3>Could not load suggestions</h3><p>${esc(error.message)}</p></div>`;
  }
}
async function loadGraph() {
  const status = document.getElementById("graphStatus").value;
  const path = "/evidence-graph/visualization" + (status ? `?verification_status=${encodeURIComponent(status)}` : "");
  const details = document.getElementById("graphDetails");
  try {
    const data = await api.get(path);
    document.getElementById("graphCounts").textContent = `${data.total_nodes ?? data.nodes?.length ?? 0} documents · ${data.total_edges ?? data.edges?.length ?? 0} relationships`;
    if (graphInstance) graphInstance.destroy();
    if (!window.cytoscape) throw new Error("Cytoscape library did not load. Check your internet connection.");
    const nodes = (data.nodes || []).map(n=>({data:{id:String(n.id),label:n.document_name||`Evidence ${n.id}`,category:n.document_category||"document"}}));
    const edges = (data.edges || []).map(e=>({data:{id:String(e.id),source:String(e.source),target:String(e.target),label:e.relationship_type||"related",status:e.verification_status||"pending",confidence:e.confidence_score,explanation:e.explanation}}));
    if (!nodes.length) { document.getElementById("cy").innerHTML='<div class="empty-state"><i class="icon icon-network"></i><h3>No connected evidence</h3><p>Relationships will appear here after documents are linked.</p></div>'; details.textContent="No graph data available."; return; }
    graphInstance = window.cytoscape({
      container:document.getElementById("cy"),elements:[...nodes,...edges],layout:{name:"cose",animate:true,padding:35,idealEdgeLength:135,nodeRepulsion:6500},
      style:[
        {selector:"node",style:{"background-color":"#2563eb","label":"data(label)","color":"#172033","font-size":10,"font-family":"Inter","text-wrap":"wrap","text-max-width":105,"text-valign":"bottom","text-margin-y":8,"width":42,"height":42,"border-width":3,"border-color":"#dbeafe"}},
        {selector:"edge",style:{"width":2,"line-color":"#f59e0b","target-arrow-color":"#f59e0b","target-arrow-shape":"triangle","curve-style":"bezier","label":"data(label)","font-size":8,"color":"#64748b","text-background-color":"#fff","text-background-opacity":1,"text-background-padding":3}},
        {selector:'edge[status = "verified"]',style:{"line-color":"#16a34a","target-arrow-color":"#16a34a","line-style":"solid"}},
        {selector:'edge[status = "rejected"]',style:{"line-color":"#dc2626","target-arrow-color":"#dc2626","line-style":"dashed"}},
        {selector:":selected",style:{"border-color":"#14b8a6","border-width":5,"line-color":"#14b8a6","target-arrow-color":"#14b8a6"}}
      ]
    });
    graphInstance.on("tap","node",event=>{const n=event.target.data();details.innerHTML=`<strong>${esc(n.label)}</strong>Evidence ID: ${esc(n.id)}<br>Category: ${esc(n.category)}`;});
    graphInstance.on("tap","edge",event=>{const e=event.target.data();details.innerHTML=`<strong>${esc(e.label)}</strong>Relationship ID: ${esc(e.id)}<br>Status: ${esc(e.status)}<br>Confidence: ${e.confidence==null?"Not supplied":esc(e.confidence)}<br><br>${esc(e.explanation)}`;});
    details.textContent="Select a document or relationship to inspect its details.";
  } catch(error) {
    document.getElementById("graphCounts").textContent="Graph unavailable";
    document.getElementById("cy").innerHTML=`<div class="empty-state"><i class="icon icon-cloud-off"></i><h3>Unable to load Evidence Graph</h3><p>${esc(error.message)}</p></div>`;
    details.textContent="Check the backend and try refreshing.";
  }
}
