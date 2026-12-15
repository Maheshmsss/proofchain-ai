import { api } from "../services/api.js";
import { canCreate, canMutate, clearSession, getCurrentUser } from "../services/auth.js";

const esc = value => String(value ?? "—").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[char]));

const resources = {
  customers: {
    title: "Customers", endpoint: "/customers/", id: "id",
    fields: [ ["company_name", "Company name", "text", true], ["email", "Email", "email"], ["phone", "Phone", "tel"], ["address", "Address", "text"] ],
    columns: [["company_name", "Company"], ["email", "Email"], ["phone", "Phone"]]
  },
  invoices: {
    title: "Invoices", endpoint: "/invoices/", id: "id",
    fields: [["invoice_number", "Invoice number", "text", true], ["customer_id", "Customer ID", "number", true], ["purchase_order_id", "Purchase order ID", "number"], ["invoice_date", "Invoice date", "date", true], ["due_date", "Due date", "date", true], ["total_amount", "Total amount (INR)", "number", true], ["status", "Status", "text"]],
    columns: [["invoice_number", "Invoice"], ["customer_id", "Customer ID"], ["invoice_date", "Invoice date"], ["due_date", "Due date"], ["total_amount", "Amount"], ["status", "Status"]]
  },
  payments: {
    title: "Payments", endpoint: "/payments/", id: "id",
    fields: [["invoice_id", "Invoice ID", "number", true], ["payment_reference", "Payment reference", "text", true], ["payment_date", "Payment date", "date", true], ["amount", "Amount (INR)", "number", true], ["payment_method", "Payment method", "text"], ["status", "Status", "text"]],
    columns: [["payment_reference", "Reference"], ["invoice_id", "Invoice ID"], ["payment_date", "Date"], ["amount", "Amount"], ["payment_method", "Method"], ["status", "Status"]]
  },
  "purchase-orders": {
    title: "Purchase Orders", endpoint: "/purchase-orders/", id: "id",
    fields: [["po_number", "PO number", "text", true], ["customer_id", "Customer ID", "number", true], ["po_date", "PO date", "date", true], ["total_amount", "Total amount (INR)", "number", true], ["total_quantity", "Total quantity", "number"], ["status", "Status", "text"]],
    columns: [["po_number", "PO number"], ["customer_id", "Customer ID"], ["po_date", "Date"], ["total_amount", "Amount"], ["total_quantity", "Quantity"], ["status", "Status"]]
  },
  deliveries: {
    title: "Deliveries", endpoint: "/deliveries/", id: "id",
    fields: [["delivery_number", "Challan number", "text", true], ["customer_id", "Customer ID", "number", true], ["purchase_order_id", "Purchase order ID", "number", true], ["delivery_date", "Delivery date", "date", true], ["quantity_delivered", "Quantity delivered", "number", true], ["status", "Status", "text"]],
    columns: [["delivery_number", "Challan"], ["customer_id", "Customer ID"], ["purchase_order_id", "PO ID"], ["delivery_date", "Date"], ["quantity_delivered", "Quantity"], ["status", "Status"]]
  }
};

const resourceBase = config => config.endpoint.replace(/\/$/, "");

export async function renderResourcePage(root, page) {
  const config = resources[page];
  if (!config) return renderUtilityPage(root, page);
  root.innerHTML = `<div class="page-heading"><div><div class="eyebrow">WORKSPACE / RECORDS</div><h1>${esc(config.title)}</h1><p>Records shown here are loaded from the ProofChain API.</p></div><div class="heading-actions"><button class="btn btn-secondary" id="reloadRows">Refresh</button>${canCreate() ? `<button class="btn btn-primary" id="showCreate">Add ${esc(config.title.endsWith("s") ? config.title.slice(0,-1) : config.title)}</button>` : ""}</div></div>
  <section class="panel" id="editorPanel" hidden><div class="panel-header"><div class="panel-title" id="editorTitle">Add record</div><button class="btn btn-secondary btn-sm" type="button" id="cancelEdit">Cancel</button></div><form id="recordForm" class="form-grid">${config.fields.map(([key,label,type,required])=>`<label>${esc(label)}<input name="${esc(key)}" type="${type}" ${required?"required":""} ${type==="number" && /amount|quantity/.test(key)?'step="0.01" min="0"':''}></label>`).join("")}<div class="form-actions"><button class="btn btn-primary" type="submit">Save record</button></div></form><p class="panel-subtitle" id="formMessage" role="status"></p></section>
  <section class="panel"><div class="panel-header"><div class="panel-title">${esc(config.title)} records</div><label class="global-search"><i class="icon icon-search"></i><input id="recordSearch" type="search" placeholder="Search loaded records"></label></div><div class="table-wrap" id="recordTable">Loading records…</div></section>`;
  const form = root.querySelector("#recordForm"), panel = root.querySelector("#editorPanel"), message = root.querySelector("#formMessage");
  let records = [], editing = null;
  const refresh = async () => {
    const target = root.querySelector("#recordTable");
    target.textContent = "Loading records…";
    try { records = await api.get(config.endpoint); draw(); }
    catch (error) { target.innerHTML = `<div class="empty-state"><h3>Could not load ${esc(config.title.toLowerCase())}</h3><p>${esc(error.message)}</p></div>`; }
  };
  const draw = () => {
    const q = root.querySelector("#recordSearch").value.trim().toLowerCase();
    const visible = records.filter(item => JSON.stringify(item).toLowerCase().includes(q));
    const allowMutate = canMutate();
    root.querySelector("#recordTable").innerHTML = visible.length ? `<table><thead><tr>${config.columns.map(([,label])=>`<th>${esc(label)}</th>`).join("")}${allowMutate ? "<th>Actions</th>" : ""}</tr></thead><tbody>${visible.map(item=>`<tr>${config.columns.map(([key])=>`<td>${esc(item[key])}</td>`).join("")}${allowMutate ? `<td><button class="btn btn-secondary btn-sm" data-edit="${esc(item.id)}">Edit</button> <button class="btn btn-secondary btn-sm" data-delete="${esc(item.id)}">Delete</button></td>` : ""}</tr>`).join("")}</tbody></table>` : `<div class="empty-state"><h3>${records.length ? "No matching records" : `No ${esc(config.title.toLowerCase())} yet`}</h3><p>${records.length ? "Change the search to see more records." : "Add a record to begin."}</p></div>`;
  };
  root.querySelector("#recordSearch").addEventListener("input", draw);
  root.querySelector("#reloadRows").onclick = refresh;
  const showCreateBtn = root.querySelector("#showCreate");
  if (showCreateBtn) {
    showCreateBtn.onclick = () => { editing = null; form.reset(); root.querySelector("#editorTitle").textContent = "Add record"; message.textContent = ""; panel.hidden = false; };
  }
  root.querySelector("#cancelEdit").onclick = () => { panel.hidden = true; };
  root.querySelector("#recordTable").addEventListener("click", async event => {
    const edit = event.target.closest("[data-edit]"), remove = event.target.closest("[data-delete]");
    if (edit) { const item = records.find(row=>String(row.id)===edit.dataset.edit); editing=item.id; for (const [key] of config.fields) form.elements[key].value=item[key] ?? ""; root.querySelector("#editorTitle").textContent=`Edit ${config.title.slice(0,-1)} #${item.id}`; message.textContent=""; panel.hidden=false; }
    if (remove && confirm(`Delete this ${config.title.slice(0,-1).toLowerCase()} record? This cannot be undone.`)) { try { await api.delete(`${resourceBase(config)}/${remove.dataset.delete}`); await refresh(); } catch(error) { window.alert(`Delete failed: ${error.message}`); } }
  });
  form.onsubmit = async event => {
    event.preventDefault();
    const body = Object.fromEntries(config.fields.map(([key,,type])=>[key, form.elements[key].value === "" ? null : type === "number" ? Number(form.elements[key].value) : form.elements[key].value]));
    try { if (editing) await api.put(`${resourceBase(config)}/${editing}`, body); else await api.post(config.endpoint, body); panel.hidden=true; await refresh(); }
    catch(error) { message.textContent=error.message; }
  };
  await refresh();
}

async function renderUtilityPage(root, page) {
  const utility = {
    documents: ["Documents & Evidence", "Upload a source document and inspect stored metadata.", "/documents/"],
    investigations: ["Investigations", "Invoice payment summaries from the investigation endpoint.", "/investigations/"],
    reports: ["Reports", "Financial summary calculated from current database records.", "/reports/summary"],
    "audit-logs": ["Audit Logs", "Recorded application activity.", "/audit-logs/"],
    settings: ["Settings", "Application and database service status.", null]
  }[page];
  if (!utility) return;
  const [title, description, endpoint] = utility;
  root.innerHTML = `<div class="page-heading"><div><div class="eyebrow">WORKSPACE</div><h1>${esc(title)}</h1><p>${esc(description)}</p></div><div class="heading-actions"><button class="btn btn-secondary" id="utilityRefresh">Refresh</button></div></div>${page==="documents" && canCreate() ?`<section class="panel"><div class="panel-title">Upload document</div><form id="uploadForm" class="form-grid"><label>File(s)<input name="file" type="file" accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.csv,.docx,.txt" multiple required></label><label>Document category<select name="document_category" required><option value="">Choose category</option><option>invoice</option><option>purchase_order</option><option>delivery_challan</option><option>bank_statement</option><option>payment_proof</option><option>email</option><option>credit_note</option><option>agreement</option><option>other</option></select></label><label>Invoice ID (optional)<input name="invoice_id" type="number" min="1"></label><label>Purchase order ID (optional)<input name="purchase_order_id" type="number" min="1"></label><label>Description<input name="description" type="text"></label><div class="form-actions"><button class="btn btn-primary">Upload</button></div><p id="uploadMessage" role="status"></p></form></section>`:""}<section class="panel"><div class="panel-title">${esc(title)}</div><div class="table-wrap" id="utilityContent">Loading…</div></section><section class="panel" id="phase5DocDetail" hidden style="margin-top:16px"><div class="panel-header"><div class="panel-title" id="phase5DocDetailTitle">Document Intelligence</div><button class="btn btn-secondary btn-sm" id="closePhase5DocDetail" type="button">Close</button></div><div id="phase5DocDetailBody" style="padding:0 18px 18px"></div></section>`;
  const output=root.querySelector("#utilityContent");
  const detailPanel=root.querySelector("#phase5DocDetail");
  const detailBody=root.querySelector("#phase5DocDetailBody");
  root.querySelector("#closePhase5DocDetail")?.addEventListener("click",()=>{detailPanel.hidden=true;});
  const refresh=async()=>{
    if(page==="settings") { try { const user=getCurrentUser(); const [health,ready]=await Promise.all([api.get("/health"),api.get("/ready").catch(e=>({status:"unavailable",detail:e.message}))]); output.innerHTML=`<dl><dt>Signed in user</dt><dd>${esc(user?.email)} (role: ${esc(user?.role)}, org #${esc(user?.organization_id)})</dd><dt>Application</dt><dd>${esc(health.status)}</dd><dt>Environment</dt><dd>${esc(health.environment)}</dd><dt>Database</dt><dd>${esc(ready.status)}${ready.detail?`: ${esc(ready.detail)}`:""}</dd><dt>AI provider</dt><dd>Groq / Sentence Transformers (configured via server environment)</dd></dl><div style="padding:12px 0"><button class="btn btn-secondary btn-sm" id="logoutAllDevices" type="button">Sign out of all sessions</button></div>`; output.querySelector("#logoutAllDevices")?.addEventListener("click", async () => { try { await api.auth.logout(true); clearSession(); } catch (err) { window.alert(err.message); } }); } catch(error) { output.textContent=error.message; } return; }
    try { const data=await api.get(endpoint); const rows=Array.isArray(data)?data:[data]; if(!rows.length){output.innerHTML=`<div class="empty-state"><h3>No records available</h3></div>`;return;} const keys=Object.keys(rows[0]).filter(k=>!/(file_path|extracted_text|extracted_data)/i.test(k)); const allowCreate=canCreate(); const allowMutate=canMutate(); output.innerHTML=`<table><thead><tr>${keys.map(k=>`<th>${esc(k.replaceAll("_"," "))}</th>`).join("")}${page==="documents" || page==="investigations"?"<th>Actions</th>":""}</tr></thead><tbody>${rows.map(row=>`<tr>${keys.map(k=>`<td>${esc(row[k])}</td>`).join("")}${page==="documents"?`<td><button class="btn btn-secondary btn-sm" type="button" data-preview="${esc(row.id)}">Preview</button> <button class="btn btn-secondary btn-sm" type="button" data-download="${esc(row.id)}" data-filename="${esc(row.document_name)}">Download</button> <button class="btn btn-secondary btn-sm" type="button" data-status="${esc(row.id)}">Inspect</button>${allowCreate ? ` <button class="btn btn-secondary btn-sm" type="button" data-extract="${esc(row.id)}">Extract</button> <button class="btn btn-secondary btn-sm" type="button" data-struct="${esc(row.id)}">AI Fields</button> <button class="btn btn-secondary btn-sm" type="button" data-index-rag="${esc(row.id)}">Index RAG</button> <button class="btn btn-secondary btn-sm" type="button" data-doc-summary="${esc(row.id)}">Summary</button>` : ""}${allowMutate ? ` <button class="btn btn-secondary btn-sm" type="button" data-doc-delete="${esc(row.id)}">Delete</button>` : ""}</td>`: page==="investigations" && allowCreate ? `<td><button class="btn btn-secondary btn-sm" type="button" data-inv-summary="${esc(row.invoice_id)}">AI Summary</button></td>` : page==="investigations" ? `<td>—</td>` : ""}</tr>`).join("")}</tbody></table>`; }
    catch(error) { output.innerHTML=`<div class="empty-state"><h3>Could not load data</h3><p>${esc(error.message)}</p></div>`; }
  };
  root.querySelector("#utilityRefresh").onclick=refresh;
  if(page==="investigations") {
    output.addEventListener("click", async event=>{
      const btn=event.target.closest("[data-inv-summary]");
      if(!btn) return;
      btn.disabled=true;
      try {
        const res=await api.post(`/ai/summaries/investigation/${btn.dataset.invSummary}`,{});
        root.querySelector("#phase5DocDetailTitle").textContent=`AI Investigation Summary #${res.id}`;
        detailBody.innerHTML=`<p style="white-space:pre-wrap">${esc(res.summary_text)}</p><small class="panel-subtitle">Model: ${esc(res.model_name)} · Status: ${esc(res.approval_status)}</small>`;
        detailPanel.hidden=false;
      } catch(error) { window.alert(`Summary failed: ${error.message}`); }
      finally { btn.disabled=false; }
    });
  }
  if(page==="documents") { const uploadForm=root.querySelector("#uploadForm"); if (uploadForm) { uploadForm.onsubmit=async event=>{event.preventDefault();const form=event.currentTarget;if(!form.elements.invoice_id.value&&!form.elements.purchase_order_id.value){root.querySelector("#uploadMessage").textContent="Enter an invoice ID or purchase order ID.";return;}const files=Array.from(form.elements.file.files||[]);const message=root.querySelector("#uploadMessage");try{if(files.length>1){const batch=new FormData();for(const f of files)batch.append("files",f);for(const key of ["document_category","invoice_id","purchase_order_id","description"])if(form.elements[key].value)batch.append(key,form.elements[key].value);const res=await api.upload("/documents/upload-batch",batch);message.textContent=`Uploaded ${res.uploaded.length} file(s), ${res.errors.length} failed.`;}else{const data=new FormData();for(const key of ["file","document_category","invoice_id","purchase_order_id","description"])if(form.elements[key].value)data.append(key,key==="file"?files[0]:form.elements[key].value);await api.upload("/documents/upload",data);message.textContent="Upload complete.";}form.reset();await refresh();}catch(error){message.textContent=`Upload failed: ${error.message}`;}}; } output.addEventListener("click",async event=>{const previewBtn=event.target.closest("[data-preview]");if(previewBtn){try{const blob=await api.fetchBlob(`/documents/${previewBtn.dataset.preview}/preview`);const blobUrl=URL.createObjectURL(blob);window.open(blobUrl,"_blank","noopener,noreferrer");setTimeout(()=>URL.revokeObjectURL(blobUrl),60000);}catch(error){window.alert(`Preview failed: ${error.message}`);}return;}const downloadBtn=event.target.closest("[data-download]");if(downloadBtn){try{const blob=await api.fetchBlob(`/documents/${downloadBtn.dataset.download}/download`);const blobUrl=URL.createObjectURL(blob);const link=document.createElement("a");link.href=blobUrl;link.download=downloadBtn.dataset.filename||"document";document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(blobUrl),10000);}catch(error){window.alert(`Download failed: ${error.message}`);}return;}const statusBtn=event.target.closest("[data-status]");if(statusBtn){try{const [st,pages,exts]=await Promise.all([api.get(`/documents/${statusBtn.dataset.status}/status`),api.get(`/documents/${statusBtn.dataset.status}/pages`),api.get(`/ai/extractions/${statusBtn.dataset.status}`)]);root.querySelector("#phase5DocDetailTitle").textContent=`Document #${st.evidence_id}: ${st.document_name}`;const extHtml=exts.length?`<div style="margin-top:12px"><strong>Structured Extraction #${esc(exts[0].id)} (${esc(exts[0].status)})</strong><pre style="background:#f8fafc;padding:10px;border-radius:8px;overflow:auto">${esc(JSON.stringify(exts[0].user_confirmed||exts[0].ai_extracted,null,2))}</pre>${canMutate()?`<button class="btn btn-primary btn-sm" id="confirmExtBtn" type="button">Confirm AI Fields</button>`:""}</div>`:"";detailBody.innerHTML=`<p>Status: <strong>${esc(st.processing_status)}</strong> · Size: ${esc(st.file_size)} bytes · SHA-256: <code>${esc(st.sha256_checksum)}</code></p>${pages.length?`<strong>Pages (${pages.length})</strong>${pages.map(p=>`<div style="margin:6px 0;padding:8px;background:#f8fafc;border-radius:8px"><strong>Page ${esc(p.page_number)}</strong> (${esc(p.extraction_method)}, ${esc(p.status)})<pre style="margin:4px 0 0;white-space:pre-wrap">${esc((p.extracted_text||"").slice(0,500))}</pre></div>`).join("")}`:"<p class='panel-subtitle'>No extracted pages yet.</p>"}${extHtml}`;detailPanel.hidden=false;detailBody.querySelector("#confirmExtBtn")?.addEventListener("click",async()=>{await api.put(`/ai/extractions/${exts[0].id}/review`,{confirmed_fields:exts[0].ai_extracted,decision:"confirmed"});statusBtn.click();});}catch(error){window.alert(`Inspect failed: ${error.message}`);}return;}const structBtn=event.target.closest("[data-struct]");if(structBtn){structBtn.disabled=true;try{const res=await api.post(`/ai/extractions/${structBtn.dataset.struct}`,{});window.alert(`Structured extraction complete (${res.document_type}). Click Inspect to review.`);}catch(error){window.alert(`Structured extraction failed: ${error.message}`);}finally{structBtn.disabled=false;}return;}const ragBtn=event.target.closest("[data-index-rag]");if(ragBtn){ragBtn.disabled=true;try{const res=await api.post(`/ai/search/index/${ragBtn.dataset.indexRag}`,{});window.alert(`Indexed ${res.chunks_indexed} chunk(s) into RAG store.`);}catch(error){window.alert(`Indexing failed: ${error.message}`);}finally{ragBtn.disabled=false;}return;}const sumBtn=event.target.closest("[data-doc-summary]");if(sumBtn){sumBtn.disabled=true;try{const res=await api.post(`/ai/summaries/document/${sumBtn.dataset.docSummary}`,{});root.querySelector("#phase5DocDetailTitle").textContent=`Document Summary #${res.id}`;detailBody.innerHTML=`<p style="white-space:pre-wrap">${esc(res.summary_text)}</p>`;detailPanel.hidden=false;}catch(error){window.alert(`Summary failed: ${error.message}`);}finally{sumBtn.disabled=false;}return;}const delBtn=event.target.closest("[data-doc-delete]");if(delBtn && confirm("Delete this document, extracted pages, and RAG vectors? This cannot be undone.")){try{await api.delete(`/documents/${delBtn.dataset.docDelete}`);detailPanel.hidden=true;await refresh();}catch(error){window.alert(`Delete failed: ${error.message}`);}return;}const button=event.target.closest("[data-extract]");if(button){button.disabled=true;try{const result=await api.post(`/documents/${button.dataset.extract}/extract`,{});window.alert(`Extraction finished (${result.page_count || 1} page(s)).`);await refresh();}catch(error){window.alert(`Extraction failed: ${error.message}`);}finally{button.disabled=false;}}}); }
  await refresh();
}
