export function renderPlaceholder(root, title, description) {
  root.innerHTML = `<div class="page-heading"><div><div class="eyebrow">PROOFCHAIN AI WORKSPACE</div><h1>${title}</h1><p>${description}</p></div></div><section class="panel"><div class="empty-state"><i class="icon icon-construction"></i><h3>Page foundation ready</h3><p>This page layout is reserved. It will be connected to the corresponding FastAPI endpoints in the next development phase.</p></div></section>`;
}
