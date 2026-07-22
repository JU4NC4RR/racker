// Rack Orquestator — frontend logic
const API = (window.RACK_API || "/api");

let state = { rack: null, catalog: [] };
let autoTimer = null;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
async function api(path, options = {}) {
  const res = await fetch(API + path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  return res.json();
}

function toast(msg, type = "") {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = "toast " + type;
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.add("hidden"), 3000);
}

function catalogByKind(kind) {
  return state.catalog.find((c) => c.kind === kind);
}

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"]/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

// ---------------------------------------------------------------------------
// Load & render
// ---------------------------------------------------------------------------
async function load() {
  try {
    const [rack, catalog] = await Promise.all([api("/rack"), api("/catalog")]);
    state.rack = rack;
    state.catalog = catalog;
    renderAll();
  } catch (e) {
    toast("No se pudo cargar: " + e.message, "error");
  }
}

function renderAll() {
  document.getElementById("rack-name").textContent = state.rack.name;
  document.getElementById("units-input").value = state.rack.units;
  renderCatalog();
  renderRack();
  renderSummary();
  renderPieceList();
  fillKindSelect();
}

function renderCatalog() {
  const list = document.getElementById("catalog-list");
  list.innerHTML = "";
  state.catalog.forEach((item) => {
    const el = document.createElement("div");
    el.className = "catalog-item";
    el.draggable = true;
    el.dataset.kind = item.kind;
    const nodeBadge = item.nodes ? `<span class="ci-nodes" title="${item.nodes} nodos">⬡${item.nodes}</span>` : "";
    const delBtn = item.builtin ? "" : `<button class="ci-del" title="Borrar tipo">✕</button>`;
    el.innerHTML = `
      <span class="catalog-swatch" style="background:${esc(item.color)}"></span>
      <span class="ci-name">${esc(item.name)}</span>
      ${nodeBadge}
      <span class="ci-u">${item.u_size}U</span>
      <button class="ci-add" title="Añadir">+</button>
      ${delBtn}`;
    el.addEventListener("dragstart", (ev) => {
      ev.dataTransfer.setData("text/plain", item.kind);
      ev.dataTransfer.effectAllowed = "copy";
    });
    el.querySelector(".ci-add").addEventListener("click", (ev) => {
      ev.stopPropagation();
      addPieceAtFirstFreeSlot(item);
    });
    const del = el.querySelector(".ci-del");
    if (del) del.addEventListener("click", (ev) => {
      ev.stopPropagation();
      deleteCatalog(item);
    });
    list.appendChild(el);
  });
}

function statusDot(status) {
  return `<span class="p-dot ${status}" title="${status}"></span>`;
}

function renderRack() {
  const rack = document.getElementById("rack");
  rack.innerHTML = "";
  const units = state.rack.units;
  const slotH = 46, gap = 4, step = slotH + gap;

  for (let u = 1; u <= units; u++) {
    const slot = document.createElement("div");
    slot.className = "slot";
    slot.dataset.u = u;
    slot.innerHTML = `<span class="u-label">U${u}</span>`;
    slot.addEventListener("dragover", (ev) => { ev.preventDefault(); slot.classList.add("drop-hover"); });
    slot.addEventListener("dragleave", () => slot.classList.remove("drop-hover"));
    slot.addEventListener("drop", (ev) => {
      ev.preventDefault();
      slot.classList.remove("drop-hover");
      const tpl = catalogByKind(ev.dataTransfer.getData("text/plain"));
      if (tpl) createPiece(tpl, u);
    });
    rack.appendChild(slot);
  }

  state.rack.pieces.forEach((p) => {
    const el = document.createElement("div");
    el.className = "piece" + (p.nodes && p.nodes.length ? " has-nodes" : "");
    el.style.background = p.color;
    el.style.height = (p.u_size * slotH + (p.u_size - 1) * gap) + "px";
    el.style.bottom = ((p.position - 1) * step) + "px";

    const meta = [];
    if (p.ip) meta.push(esc(p.ip));
    if (p.ports) meta.push(p.ports + "p");

    let nodesHtml = "";
    if (p.nodes && p.nodes.length) {
      nodesHtml = `<div class="p-nodes">` + p.nodes.map((n) =>
        `<span class="node-chip" title="${esc(n.name)} ${esc(n.ip || "sin IP")} · ${n.status}">
           ${statusDot(n.status)}<span>${esc(n.name)}</span></span>`).join("") + `</div>`;
    }

    el.innerHTML = `
      <div class="p-head">
        ${statusDot(p.status)}
        <span class="p-name">${esc(p.name)}</span>
        <span class="p-meta">${meta.join(" · ")}</span>
      </div>
      ${nodesHtml}
      <span class="p-vents"></span>`;
    el.addEventListener("click", () => openModal(p));
    rack.appendChild(el);
  });

  rack.style.position = "relative";
  rack.style.height = (units * slotH + (units - 1) * gap) + "px";
}

function renderSummary() {
  const pieces = state.rack.pieces;
  const usedU = pieces.reduce((a, p) => a + p.u_size, 0);
  const online = pieces.filter((p) => p.status === "online").length;
  const issues = pieces.filter((p) => p.status === "offline" || p.status === "warning").length;
  document.getElementById("summary").innerHTML = `
    <div class="stat"><div class="k">Ocupación</div><div class="v">${usedU}/${state.rack.units}U</div></div>
    <div class="stat"><div class="k">Piezas</div><div class="v">${pieces.length}</div></div>
    <div class="stat"><div class="k">Online</div><div class="v" style="color:var(--ok)">${online}</div></div>
    <div class="stat"><div class="k">Incidencias</div><div class="v" style="color:var(--danger)">${issues}</div></div>`;
}

function renderPieceList() {
  const ul = document.getElementById("piece-list");
  ul.innerHTML = "";
  [...state.rack.pieces].sort((a, b) => b.position - a.position).forEach((p) => {
    const li = document.createElement("li");
    const span = p.u_size > 1 ? `U${p.position}-${p.position + p.u_size - 1}` : `U${p.position}`;
    li.innerHTML = `${statusDot(p.status)}<span>${esc(p.name)}</span><span class="pl-u">${span}</span>`;
    li.addEventListener("click", () => openModal(p));
    ul.appendChild(li);
  });
}

function fillKindSelect() {
  const sel = document.getElementById("f-kind");
  sel.innerHTML = "";
  state.catalog.forEach((c) => {
    const o = document.createElement("option");
    o.value = c.kind;
    o.textContent = c.name;
    sel.appendChild(o);
  });
}

// ---------------------------------------------------------------------------
// Placement helpers
// ---------------------------------------------------------------------------
function isFree(position, u_size, ignoreId = null) {
  if (position < 1 || position + u_size - 1 > state.rack.units) return false;
  const wanted = new Set();
  for (let i = position; i < position + u_size; i++) wanted.add(i);
  return !state.rack.pieces.some((p) => {
    if (p.id === ignoreId) return false;
    for (let i = p.position; i < p.position + p.u_size; i++) if (wanted.has(i)) return true;
    return false;
  });
}

function findFirstFree(u_size) {
  for (let u = 1; u <= state.rack.units - u_size + 1; u++) if (isFree(u, u_size)) return u;
  return null;
}

function buildNodes(tpl) {
  const n = tpl.nodes || 0;
  const arr = [];
  for (let i = 1; i <= n; i++) arr.push({ id: i, name: `Nodo ${i}`, ip: null, status: "unknown" });
  return arr;
}

async function createPiece(tpl, position) {
  let pos = position;
  if (!isFree(pos, tpl.u_size)) {
    const free = findFirstFree(tpl.u_size);
    if (free === null) return toast("No hay espacio libre para esta pieza", "error");
    pos = free;
  }
  try {
    await api("/pieces", {
      method: "POST",
      body: JSON.stringify({
        name: tpl.name, kind: tpl.kind, u_size: tpl.u_size, position: pos,
        color: tpl.color, ports: tpl.ports || 0, status: "unknown",
        nodes: buildNodes(tpl),
      }),
    });
    await load();
    toast(`"${tpl.name}" añadida en U${pos}`, "ok");
  } catch (e) {
    toast(e.message, "error");
  }
}

function addPieceAtFirstFreeSlot(tpl) {
  const free = findFirstFree(tpl.u_size);
  if (free === null) return toast("No hay espacio libre para esta pieza", "error");
  createPiece(tpl, free);
}

// ---------------------------------------------------------------------------
// Piece modal (with node editor)
// ---------------------------------------------------------------------------
function openModal(piece) {
  document.getElementById("modal-title").textContent = "Editar: " + piece.name;
  document.getElementById("f-id").value = piece.id;
  document.getElementById("f-name").value = piece.name;
  document.getElementById("f-kind").value = piece.kind;
  document.getElementById("f-usize").value = piece.u_size;
  document.getElementById("f-position").value = piece.position;
  document.getElementById("f-color").value = piece.color;
  document.getElementById("f-ip").value = piece.ip || "";
  document.getElementById("f-ports").value = piece.ports || 0;
  document.getElementById("f-status").value = piece.status;
  document.getElementById("f-notes").value = piece.notes || "";
  renderNodeRows(piece.nodes || []);
  document.getElementById("modal").classList.remove("hidden");
}

function closeModal() {
  document.getElementById("modal").classList.add("hidden");
}

function renderNodeRows(nodes) {
  const list = document.getElementById("nodes-list");
  list.innerHTML = "";
  nodes.forEach((n) => addNodeRow(n));
}

function addNodeRow(node = { name: "", ip: "", status: "unknown" }) {
  const list = document.getElementById("nodes-list");
  const row = document.createElement("div");
  row.className = "node-row";
  row.innerHTML = `
    ${statusDot(node.status || "unknown")}
    <input class="node-name" placeholder="Nombre" value="${esc(node.name || "")}" />
    <input class="node-ip" placeholder="IP" value="${esc(node.ip || "")}" />
    <button type="button" class="node-del icon-btn" title="Quitar nodo">✕</button>`;
  row.querySelector(".node-del").addEventListener("click", () => row.remove());
  list.appendChild(row);
}

function collectNodes() {
  return [...document.querySelectorAll("#nodes-list .node-row")].map((row, i) => ({
    id: i + 1,
    name: row.querySelector(".node-name").value || `Nodo ${i + 1}`,
    ip: row.querySelector(".node-ip").value || null,
    status: row.querySelector(".p-dot").className.replace("p-dot", "").trim() || "unknown",
  }));
}

async function submitPiece(ev) {
  ev.preventDefault();
  const id = document.getElementById("f-id").value;
  const payload = {
    name: document.getElementById("f-name").value,
    u_size: parseInt(document.getElementById("f-usize").value, 10),
    position: parseInt(document.getElementById("f-position").value, 10),
    color: document.getElementById("f-color").value,
    ip: document.getElementById("f-ip").value || null,
    ports: parseInt(document.getElementById("f-ports").value, 10) || 0,
    status: document.getElementById("f-status").value,
    notes: document.getElementById("f-notes").value || null,
    nodes: collectNodes(),
  };
  try {
    await api("/pieces/" + id, { method: "PUT", body: JSON.stringify(payload) });
    closeModal();
    await load();
    toast("Cambios guardados", "ok");
  } catch (e) {
    toast(e.message, "error");
  }
}

async function deletePiece() {
  const id = document.getElementById("f-id").value;
  if (!confirm("¿Eliminar esta pieza del rack?")) return;
  try {
    await api("/pieces/" + id, { method: "DELETE" });
    closeModal();
    await load();
    toast("Pieza eliminada", "ok");
  } catch (e) {
    toast(e.message, "error");
  }
}

// ---------------------------------------------------------------------------
// Create custom catalog piece
// ---------------------------------------------------------------------------
function openCatModal() { document.getElementById("cat-modal").classList.remove("hidden"); }
function closeCatModal() { document.getElementById("cat-modal").classList.add("hidden"); }

async function submitCatalog(ev) {
  ev.preventDefault();
  const payload = {
    name: document.getElementById("c-name").value,
    u_size: parseInt(document.getElementById("c-usize").value, 10),
    color: document.getElementById("c-color").value,
    ports: parseInt(document.getElementById("c-ports").value, 10) || 0,
    nodes: parseInt(document.getElementById("c-nodes").value, 10) || 0,
  };
  try {
    await api("/catalog", { method: "POST", body: JSON.stringify(payload) });
    closeCatModal();
    document.getElementById("cat-form").reset();
    await load();
    toast(`Pieza "${payload.name}" creada`, "ok");
  } catch (e) {
    toast(e.message, "error");
  }
}

async function deleteCatalog(item) {
  if (!confirm(`¿Borrar el tipo de pieza "${item.name}"?`)) return;
  try {
    await api("/catalog/" + encodeURIComponent(item.kind), { method: "DELETE" });
    await load();
    toast("Tipo de pieza borrado", "ok");
  } catch (e) {
    toast(e.message, "error");
  }
}

// ---------------------------------------------------------------------------
// Monitoring (ping)
// ---------------------------------------------------------------------------
async function pingNow(silent = false) {
  const btn = document.getElementById("ping-btn");
  btn.disabled = true;
  btn.classList.add("pinging");
  try {
    const rack = await api("/ping", { method: "POST" });
    state.rack = rack;
    renderAll();
    if (!silent) toast("Monitorización completada", "ok");
  } catch (e) {
    if (!silent) toast("Error al monitorizar: " + e.message, "error");
  } finally {
    btn.disabled = false;
    btn.classList.remove("pinging");
  }
}

function toggleAuto(ev) {
  if (ev.target.checked) {
    pingNow(true);
    autoTimer = setInterval(() => pingNow(true), 15000);
    toast("Auto-monitorización activada (cada 15s)", "ok");
  } else {
    clearInterval(autoTimer);
    autoTimer = null;
  }
}

// ---------------------------------------------------------------------------
// Export / Import
// ---------------------------------------------------------------------------
async function exportConfig() {
  try {
    const cfg = await api("/export");
    const blob = new Blob([JSON.stringify(cfg, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `rack-config-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
    toast("Configuración exportada", "ok");
  } catch (e) {
    toast("Error al exportar: " + e.message, "error");
  }
}

function importConfig(file) {
  const reader = new FileReader();
  reader.onload = async () => {
    try {
      const cfg = JSON.parse(reader.result);
      await api("/import", { method: "POST", body: JSON.stringify(cfg) });
      await load();
      toast("Configuración importada", "ok");
    } catch (e) {
      toast("Error al importar: " + e.message, "error");
    }
  };
  reader.readAsText(file);
}

// ---------------------------------------------------------------------------
// Rack actions
// ---------------------------------------------------------------------------
async function saveRack() {
  const units = parseInt(document.getElementById("units-input").value, 10);
  try {
    await api("/rack", { method: "PUT", body: JSON.stringify({ units }) });
    await load();
    toast("Rack actualizado", "ok");
  } catch (e) {
    toast(e.message, "error");
  }
}

async function seed() {
  if (!confirm("Esto reemplazará las piezas actuales por la configuración de ejemplo. ¿Continuar?")) return;
  try {
    await api("/seed", { method: "POST" });
    await load();
    toast("Configuración de ejemplo cargada", "ok");
  } catch (e) {
    toast(e.message, "error");
  }
}

// ---------------------------------------------------------------------------
// Wire up
// ---------------------------------------------------------------------------
document.getElementById("piece-form").addEventListener("submit", submitPiece);
document.getElementById("f-delete").addEventListener("click", deletePiece);
document.getElementById("modal-close").addEventListener("click", closeModal);
document.getElementById("add-node").addEventListener("click", () => addNodeRow());
document.getElementById("modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });

document.getElementById("cat-form").addEventListener("submit", submitCatalog);
document.getElementById("cat-close").addEventListener("click", closeCatModal);
document.getElementById("cat-modal").addEventListener("click", (e) => { if (e.target.id === "cat-modal") closeCatModal(); });
document.getElementById("new-part-btn").addEventListener("click", openCatModal);

document.getElementById("save-rack-btn").addEventListener("click", saveRack);
document.getElementById("seed-btn").addEventListener("click", seed);
document.getElementById("ping-btn").addEventListener("click", () => pingNow(false));
document.getElementById("auto-toggle").addEventListener("change", toggleAuto);
document.getElementById("export-btn").addEventListener("click", exportConfig);
document.getElementById("import-btn").addEventListener("click", () => document.getElementById("import-file").click());
document.getElementById("import-file").addEventListener("change", (e) => {
  if (e.target.files[0]) importConfig(e.target.files[0]);
  e.target.value = "";
});

load();
