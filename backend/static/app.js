const API = "/api";
const $ = (id) => document.getElementById(id);

const state = {
  items: [],
  category: "",
  search: "",
  purchased: "",
  priority: "",
  sort: "recent",
};

const CURRENCY = { EUR: "€", USD: "$", GBP: "£", MXN: "$" };

/* ------------------------ API helpers ------------------------ */
async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    let msg = "Error de red";
    try { msg = (await res.json()).detail || msg; } catch (_) {}
    throw new Error(msg);
  }
  return res.status === 204 ? null : res.json();
}

function buildQuery() {
  const p = new URLSearchParams();
  if (state.category) p.set("category", state.category);
  if (state.search) p.set("search", state.search);
  if (state.priority) p.set("priority", state.priority);
  if (state.purchased !== "") p.set("purchased", state.purchased);
  p.set("sort", state.sort);
  return p.toString();
}

/* ------------------------ Rendering ------------------------ */
function fmtPrice(price, currency) {
  const sym = CURRENCY[currency] || currency || "€";
  const n = Number(price || 0).toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return `${n} ${sym}`;
}

function esc(s) {
  return (s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function cardHTML(it) {
  const media = it.image_url
    ? `<img src="${esc(it.image_url)}" alt="${esc(it.name)}" loading="lazy" onerror="this.parentElement.innerHTML='<div class=\\'placeholder\\'>🎁</div>'" />`
    : `<div class="placeholder">🎁</div>`;
  const boughtFlag = it.purchased ? `<div class="bought-flag">✓ Comprado</div>` : "";
  const link = it.url
    ? `<a class="mini link" href="${esc(it.url)}" target="_blank" rel="noopener" title="Abrir enlace">🔗</a>`
    : "";
  return `
    <article class="card ${it.purchased ? "bought" : ""}" data-id="${it.id}">
      <div class="card-media">
        ${media}
        <span class="badge ${it.priority}">${it.priority}</span>
        ${boughtFlag}
      </div>
      <div class="card-body">
        <span class="card-cat">${esc(it.category)}</span>
        <h3 class="card-name">${esc(it.name)}</h3>
        ${it.description ? `<p class="card-desc">${esc(it.description)}</p>` : ""}
        <div class="card-price">${fmtPrice(it.price, it.currency)}</div>
      </div>
      <div class="card-actions">
        <button class="mini buy ${it.purchased ? "undo" : ""}" data-action="toggle">${it.purchased ? "↩ Deshacer" : "✓ Comprar"}</button>
        ${link}
        <button class="mini" data-action="edit" title="Editar">✏️</button>
        <button class="mini del" data-action="delete" title="Eliminar">🗑</button>
      </div>
    </article>`;
}

function render() {
  const grid = $("grid");
  const empty = $("empty");
  if (state.items.length === 0) {
    grid.innerHTML = "";
    empty.classList.remove("hidden");
  } else {
    empty.classList.add("hidden");
    grid.innerHTML = state.items.map(cardHTML).join("");
  }
}

function renderChips(categories) {
  const chips = $("chips");
  const cats = Object.keys(categories).sort();
  let html = `<div class="chip ${state.category === "" ? "active" : ""}" data-cat="">Todas</div>`;
  html += cats
    .map((c) => `<div class="chip ${state.category === c ? "active" : ""}" data-cat="${esc(c)}">${esc(c)} · ${categories[c]}</div>`)
    .join("");
  chips.innerHTML = html;

  // datalist for the form
  $("catlist").innerHTML = cats.map((c) => `<option value="${esc(c)}">`).join("");
}

async function refreshStats() {
  const s = await api("/stats");
  $("statTotal").textContent = s.total_items;
  $("statPending").textContent = s.pending_items;
  $("statBought").textContent = s.purchased_items;
  $("statValue").textContent = fmtPrice(s.pending_value, "EUR");
  renderChips(s.categories);
}

async function loadItems() {
  state.items = await api("/items?" + buildQuery());
  render();
}

async function refresh() {
  try {
    await Promise.all([loadItems(), refreshStats()]);
  } catch (e) {
    toast(e.message, true);
  }
}

/* ------------------------ Toasts ------------------------ */
function toast(msg, isError = false) {
  const el = document.createElement("div");
  el.className = "toast" + (isError ? " error" : "");
  el.textContent = msg;
  $("toasts").appendChild(el);
  setTimeout(() => {
    el.style.transition = "opacity .3s, transform .3s";
    el.style.opacity = "0";
    el.style.transform = "translateX(40px)";
    setTimeout(() => el.remove(), 300);
  }, 2600);
}

/* ------------------------ Modal ------------------------ */
function openModal(item = null) {
  $("itemForm").reset();
  $("itemId").value = "";
  if (item) {
    $("modalTitle").textContent = "Editar objeto";
    $("itemId").value = item.id;
    $("f_name").value = item.name;
    $("f_price").value = item.price;
    $("f_currency").value = item.currency;
    $("f_category").value = item.category;
    $("f_priority").value = item.priority;
    $("f_url").value = item.url || "";
    $("f_image").value = item.image_url || "";
    $("f_description").value = item.description || "";
  } else {
    $("modalTitle").textContent = "Nuevo objeto";
    $("f_priority").value = "media";
    $("f_currency").value = "EUR";
  }
  $("modal").classList.remove("hidden");
  setTimeout(() => $("f_name").focus(), 60);
}
function closeModal() { $("modal").classList.add("hidden"); }

async function submitForm(e) {
  e.preventDefault();
  const id = $("itemId").value;
  const payload = {
    name: $("f_name").value.trim(),
    price: parseFloat($("f_price").value) || 0,
    currency: $("f_currency").value,
    category: $("f_category").value.trim() || "General",
    priority: $("f_priority").value,
    url: $("f_url").value.trim() || null,
    image_url: $("f_image").value.trim() || null,
    description: $("f_description").value.trim() || null,
  };
  if (!payload.name) { toast("El nombre es obligatorio", true); return; }
  try {
    if (id) {
      await api(`/items/${id}`, { method: "PUT", body: JSON.stringify(payload) });
      toast("Objeto actualizado");
    } else {
      await api("/items", { method: "POST", body: JSON.stringify(payload) });
      toast("Objeto añadido a la lista");
    }
    closeModal();
    await refresh();
  } catch (err) {
    toast(err.message, true);
  }
}

/* ------------------------ Card actions ------------------------ */
async function onGridClick(e) {
  const btn = e.target.closest("[data-action]");
  if (!btn) return;
  const card = e.target.closest(".card");
  const id = card.dataset.id;
  const action = btn.dataset.action;
  const item = state.items.find((i) => String(i.id) === String(id));

  if (action === "toggle") {
    try {
      await api(`/items/${id}/toggle`, { method: "PATCH" });
      await refresh();
    } catch (err) { toast(err.message, true); }
  } else if (action === "edit") {
    openModal(item);
  } else if (action === "delete") {
    if (!confirm(`¿Eliminar "${item.name}" de la lista?`)) return;
    try {
      await api(`/items/${id}`, { method: "DELETE" });
      card.style.transition = "opacity .25s, transform .25s";
      card.style.opacity = "0";
      card.style.transform = "scale(.9)";
      setTimeout(refresh, 220);
      toast("Objeto eliminado");
    } catch (err) { toast(err.message, true); }
  }
}

/* ------------------------ Theme ------------------------ */
function initTheme() {
  const saved = localStorage.getItem("wl-theme") || "dark";
  document.documentElement.setAttribute("data-theme", saved);
  $("themeToggle").textContent = saved === "dark" ? "🌙" : "☀️";
}
function toggleTheme() {
  const cur = document.documentElement.getAttribute("data-theme");
  const next = cur === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  localStorage.setItem("wl-theme", next);
  $("themeToggle").textContent = next === "dark" ? "🌙" : "☀️";
}

/* ------------------------ Debounce ------------------------ */
function debounce(fn, ms) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

/* ------------------------ Wire up ------------------------ */
function init() {
  initTheme();
  $("openAdd").addEventListener("click", () => openModal());
  $("closeModal").addEventListener("click", closeModal);
  $("cancelModal").addEventListener("click", closeModal);
  $("modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
  $("itemForm").addEventListener("submit", submitForm);
  $("grid").addEventListener("click", onGridClick);
  $("themeToggle").addEventListener("click", toggleTheme);

  $("search").addEventListener("input", debounce((e) => { state.search = e.target.value.trim(); loadItems(); }, 280));
  $("filterPurchased").addEventListener("change", (e) => { state.purchased = e.target.value; loadItems(); });
  $("filterPriority").addEventListener("change", (e) => { state.priority = e.target.value; loadItems(); });
  $("sort").addEventListener("change", (e) => { state.sort = e.target.value; loadItems(); });
  $("chips").addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    state.category = chip.dataset.cat;
    refresh();
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeModal();
    if (e.key === "n" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); openModal(); }
  });

  refresh();
}

document.addEventListener("DOMContentLoaded", init);
