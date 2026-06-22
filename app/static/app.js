const state = { items: [], filters: {}, selected: {}, search: "", timer: null };
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

const fieldLabels = {
  garment_type: "Garment type", style: "Style", material: "Material", color_palette: "Color",
  pattern: "Pattern", season: "Season", occasion: "Occasion", consumer_profile: "Consumer",
  trend_notes: "Trend notes", continent: "Continent", country: "Country", city: "City",
  year: "Year", month: "Month", designer: "Designer", tags: "Your tags",
};

function escapeHtml(value = "") {
  return String(value).replace(/[&<>'"]/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"})[char]);
}

async function api(path, options) {
  const response = await fetch(path, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || `Request failed (${response.status})`);
  return body;
}

function showNotice(message = "") {
  const notice = $("#notice");
  notice.textContent = message;
  notice.hidden = !message;
}

function queryString() {
  const params = new URLSearchParams();
  if (state.search) params.set("search", state.search);
  Object.entries(state.selected).forEach(([field, values]) => values.forEach(value => params.append(field, value)));
  return params.toString();
}

function skeletons() {
  const gallery = $("#gallery");
  gallery.innerHTML = "";
  for (let i = 0; i < 6; i++) gallery.append($("#skeletonTemplate").content.cloneNode(true));
}

async function loadItems() {
  skeletons();
  showNotice();
  try {
    const result = await api(`/api/items?${queryString()}`);
    state.items = result.items;
    renderGallery();
  } catch (error) {
    $("#gallery").innerHTML = "";
    showNotice(error.message);
  }
}

async function loadFilters() {
  const result = await api("/api/filters");
  state.filters = result.filters;
  renderFilters();
}

function renderFilters() {
  const container = $("#filters");
  container.innerHTML = Object.entries(fieldLabels).map(([field, label], index) => {
    const options = state.filters[field] || [];
    if (!options.length) return "";
    const selected = new Set(state.selected[field] || []);
    return `<details ${index < 3 ? "open" : ""}><summary>${label}</summary><div class="filter-options">
      ${options.map(option => `<label class="filter-option">
        <input type="checkbox" data-field="${field}" value="${escapeHtml(option.value)}" ${selected.has(option.value) ? "checked" : ""}>
        <span>${escapeHtml(option.value)}</span><small>${option.count}</small>
      </label>`).join("")}
    </div></details>`;
  }).join("");
  $$("input[type=checkbox]", container).forEach(input => input.addEventListener("change", onFilterChange));
  renderActiveFilters();
}

function onFilterChange(event) {
  const { field } = event.target.dataset;
  state.selected[field] = $$( `input[data-field="${field}"]:checked`, $("#filters") ).map(input => input.value);
  if (!state.selected[field].length) delete state.selected[field];
  renderActiveFilters();
  loadItems();
}

function renderActiveFilters() {
  const active = $("#activeFilters");
  const chips = [];
  Object.entries(state.selected).forEach(([field, values]) => values.forEach(value => chips.push(
    `<button class="filter-chip" data-field="${field}" data-value="${escapeHtml(value)}">${escapeHtml(value)}</button>`
  )));
  active.innerHTML = chips.join("");
  $$("button", active).forEach(button => button.addEventListener("click", () => {
    state.selected[button.dataset.field] = state.selected[button.dataset.field].filter(v => v !== button.dataset.value);
    if (!state.selected[button.dataset.field].length) delete state.selected[button.dataset.field];
    renderFilters();
    loadItems();
  }));
}

function titleFor(item) {
  const type = item.attributes.garment_type?.[0] || "Garment reference";
  const style = item.attributes.style?.[0];
  return style ? `${style} ${type}` : type;
}

function renderGallery() {
  const gallery = $("#gallery");
  $("#resultCount").textContent = state.items.length;
  $("#emptyState").hidden = state.items.length > 0;
  gallery.innerHTML = state.items.map(item => {
    const location = [item.context.city, item.context.country].filter(Boolean).join(", ") || "Location not set";
    const garment = item.attributes.garment_type?.[0] || "Reference";
    const hasAnnotation = item.annotations.tags.length || item.annotations.notes;
    return `<article class="card" tabindex="0" data-id="${item.id}" aria-label="Open ${escapeHtml(titleFor(item))}">
      <div class="card-image"><img src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.description)}" loading="lazy">
        <span class="model-badge">${escapeHtml(item.ai_provider)}</span>${hasAnnotation ? '<span class="annotation-dot" title="Has designer annotations"></span>' : ""}
      </div>
      <div class="card-body"><p class="card-kicker">${escapeHtml(garment)}</p><h3>${escapeHtml(titleFor(item))}</h3>
        <p class="card-description">${escapeHtml(item.description)}</p>
        <div class="meta-row"><span>${escapeHtml(location)}</span><span>${escapeHtml(item.captured_at)}</span></div>
      </div></article>`;
  }).join("");
  $$(".card", gallery).forEach(card => {
    const open = () => openDetail(Number(card.dataset.id));
    card.addEventListener("click", open);
    card.addEventListener("keydown", event => { if (["Enter", " "].includes(event.key)) { event.preventDefault(); open(); } });
  });
}

function openDetail(id) {
  const item = state.items.find(candidate => candidate.id === id);
  if (!item) return;
  const attributes = Object.entries(fieldLabels).filter(([field]) => item.attributes[field]?.length);
  const dialog = $("#detailDialog");
  $("#detailContent").innerHTML = `<div class="detail-grid">
    <div class="detail-image"><img src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.description)}"></div>
    <section class="detail-copy"><button class="icon-button detail-close" aria-label="Close">×</button>
      <p class="eyebrow">${escapeHtml(item.attributes.garment_type?.[0] || "REFERENCE")}</p>
      <h2>${escapeHtml(titleFor(item))}</h2><p class="detail-description">${escapeHtml(item.description)}</p>
      <div class="detail-context"><span>⌖ ${escapeHtml([item.context.city, item.context.country].filter(Boolean).join(", ") || "No location")}</span><span>◷ ${escapeHtml(item.captured_at)}</span><span>✎ ${escapeHtml(item.designer || "Unassigned")}</span></div>
      <dl class="attribute-list">${attributes.map(([field, label]) => `<div class="attribute"><dt>${label} · AI</dt><dd>${item.attributes[field].map(escapeHtml).join(", ")}</dd></div>`).join("")}</dl>
      <form class="annotation-form" data-id="${item.id}"><h3>Your annotations</h3><p>Designer-entered notes are stored separately from AI metadata and included in search.</p>
        <label>Tags (comma-separated)<input name="tags" value="${escapeHtml(item.annotations.tags.join(", "))}" placeholder="texture, review for AW27"></label>
        <label>Notes<textarea name="notes" placeholder="Construction detail, source, or follow-up…">${escapeHtml(item.annotations.notes)}</textarea></label>
        <button class="primary-button" type="submit">Save annotations</button>
      </form>
    </section></div>`;
  $(".detail-close", dialog).addEventListener("click", () => dialog.close());
  $(".annotation-form", dialog).addEventListener("submit", saveAnnotations);
  dialog.showModal();
}

async function saveAnnotations(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const button = $("button", form);
  button.disabled = true;
  try {
    const tags = form.elements.tags.value.split(",").map(value => value.trim()).filter(Boolean);
    const updated = await api(`/api/items/${form.dataset.id}/annotations`, {
      method: "PATCH", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ tags, notes: form.elements.notes.value }),
    });
    const index = state.items.findIndex(item => item.id === updated.id);
    state.items[index] = updated;
    $("#detailDialog").close();
    renderGallery();
    await loadFilters();
  } catch (error) { alert(error.message); }
  finally { button.disabled = false; }
}

function clearAll() {
  state.selected = {};
  state.search = "";
  $("#searchInput").value = "";
  renderFilters();
  loadItems();
}

function initUpload() {
  const dialog = $("#uploadDialog");
  const form = $("#uploadForm");
  const input = $("#imageInput");
  const dropzone = $("#dropzone");
  form.elements.captured_at.value = new Date().toISOString().slice(0, 10);
  $("#openUpload").addEventListener("click", () => dialog.showModal());
  $$(".close-dialog", dialog).forEach(button => button.addEventListener("click", () => dialog.close()));
  ["dragenter", "dragover"].forEach(name => dropzone.addEventListener(name, event => { event.preventDefault(); dropzone.classList.add("dragging"); }));
  ["dragleave", "drop"].forEach(name => dropzone.addEventListener(name, event => { event.preventDefault(); dropzone.classList.remove("dragging"); }));
  dropzone.addEventListener("drop", event => { if (event.dataTransfer.files.length) { input.files = event.dataTransfer.files; previewFile(input.files[0]); } });
  input.addEventListener("change", () => previewFile(input.files[0]));
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const button = $("#uploadSubmit");
    $(".button-label", button).textContent = "Classifying…";
    $(".spinner", button).hidden = false;
    button.disabled = true;
    try {
      await api("/api/upload", { method: "POST", body: new FormData(form) });
      dialog.close(); form.reset(); $("#uploadPreview").hidden = true; $("#fileLabel").textContent = "Drop a garment photo here";
      form.elements.captured_at.value = new Date().toISOString().slice(0, 10);
      await Promise.all([loadItems(), loadFilters()]);
    } catch (error) { showNotice(error.message); dialog.close(); }
    finally { $(".button-label", button).textContent = "Classify & add"; $(".spinner", button).hidden = true; button.disabled = false; }
  });
}

function previewFile(file) {
  if (!file) return;
  $("#fileLabel").textContent = file.name;
  const preview = $("#uploadPreview");
  preview.src = URL.createObjectURL(file); preview.hidden = false;
}

async function init() {
  initUpload();
  $("#clearFilters").addEventListener("click", clearAll);
  $("#emptyClear").addEventListener("click", clearAll);
  $("#filterToggle").addEventListener("click", () => $(".sidebar").classList.toggle("open"));
  $("#searchInput").addEventListener("input", event => {
    clearTimeout(state.timer); state.timer = setTimeout(() => { state.search = event.target.value.trim(); loadItems(); }, 260);
  });
  document.addEventListener("keydown", event => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") { event.preventDefault(); $("#searchInput").focus(); }
  });
  try {
    const health = await api("/api/health");
    $("#modelLabel").textContent = health.classifier === "local-demo" ? "Offline demo classifier" : health.classifier;
    await Promise.all([loadFilters(), loadItems()]);
  } catch (error) { showNotice(error.message); }
}

init();

