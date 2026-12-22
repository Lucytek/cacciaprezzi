// Ricerca, ricerche recenti e ordinamento.
"use strict";

let current = null;
const SORTS = { cheap: "Prezzo: dal più basso", dear: "Prezzo: dal più alto", best: "Migliore (prezzo e affidabilità)", rating: "Negozio più affidabile" };
let sortMode = SORTS[store.get("sort", "cheap")] ? store.get("sort", "cheap") : "cheap";

const MAX_RECENT = 5;  // ricerche recenti salvate sul dispositivo: oltre, la più vecchia viene tolta

function getRecent() {
  // Ripulisce anche le liste salvate dalle versioni precedenti, che ne tenevano fino a 6.
  const rec = store.get("recent", []);
  const ok = Array.isArray(rec) ? rec.filter(x => typeof x === "string" && x.trim()).slice(0, MAX_RECENT) : [];
  if (!Array.isArray(rec) || ok.length !== rec.length) store.set("recent", ok);
  return ok;
}

function addRecent(q) {
  store.set("recent", [q, ...getRecent().filter(x => x.toLowerCase() !== q.toLowerCase())].slice(0, MAX_RECENT));
}

function renderRecent() {
  const rec = getRecent();
  $("#recent").innerHTML = rec.map((q, i) => `<span class="chip recent-chip">
      <button class="linklike" data-q="${esc(q)}" aria-label="Cerca di nuovo ${esc(q)}">${esc(q)}</button>
      <button class="x" data-del="${i}" aria-label="Rimuovi ${esc(q)} dalle ricerche recenti">×</button>
    </span>`).join("") +
    (rec.length ? `<button class="chip" data-clear="1" aria-label="Cancella tutte le ricerche recenti">Cancella</button>` : "");
}

$("#recent").addEventListener("click", e => {
  const del = e.target.closest("[data-del]");
  if (del) {
    const rec = getRecent();
    rec.splice(+del.dataset.del, 1);
    store.set("recent", rec);
    renderRecent();
    return;
  }
  if (e.target.closest("[data-clear]")) { store.set("recent", []); renderRecent(); return; }
  const b = e.target.closest("[data-q]");
  if (b) { $("#q").value = b.dataset.q; runSearch(b.dataset.q); }
});

$("#search-form").addEventListener("submit", e => {
  e.preventDefault();
  const q = $("#q").value.trim();
  if (q.length < 2) { toast("Scrivi almeno 2 caratteri"); return; }
  $("#q").blur();
  runSearch(q);
});

async function runSearch(q, refresh = false, url = null) {
  const box = $("#results");
  box.innerHTML = `<div class="loading"><div class="spinner"></div>Confronto i negozi…</div>`;
  window.scrollTo(0, 0);
  try {
    current = await api(`/api/search?q=${encodeURIComponent(q)}${url ? "&url=" + encodeURIComponent(url) : ""}${refresh ? "&refresh=1" : ""}`);
    if (!url) {
      // Un link Amazon o un codice a barre diventano il nome del prodotto: è quello che si salva tra le recenti.
      const renamed = (/https?:\/\//i.test(q) || current.barcode) && current.query;
      if (renamed) $("#q").value = renamed;
      addRecent(renamed || q);
      renderRecent();
    }
    renderResults();
    if (current.offers.length && !current.generic) loadCoupons(current.offers.slice(0, 3).map(o => o.shop));
  } catch (err) {
    box.innerHTML = `<div class="empty">${esc(err.message)}</div>`;
  }
}

function sorted(offers) {
  const a = [...offers];
  if (sortMode === "cheap") a.sort((x, y) => x.total - y.total);
  else if (sortMode === "dear") a.sort((x, y) => y.total - x.total);
  else if (sortMode === "rating") a.sort((x, y) => (y.shop_rating ?? 0) * Math.min((y.shop_ratings ?? 0) / 30, 1) - (x.shop_rating ?? 0) * Math.min((x.shop_ratings ?? 0) / 30, 1) || x.total - y.total);
  else a.sort((x, y) => y.score - x.score);
  return a;
}

function sortedOptions(opts) {
  // Conserva l'indice originale: serve al tocco per sapere quale modello è stato scelto.
  const a = opts.map((o, i) => [o, i]);
  const p = o => o.price_from ?? (sortMode === "dear" ? -Infinity : Infinity);
  if (sortMode === "cheap") a.sort((x, y) => p(x[0]) - p(y[0]));
  else if (sortMode === "dear") a.sort((x, y) => p(y[0]) - p(x[0]));
  return a;  // "Migliore"/"affidabile": ordine di popolarità
}

function sortControl() {
  return `<label class="sortbar"><span class="small muted">Ordina per</span>
    <select id="sort" aria-label="Ordina risultati">${Object.entries(SORTS).map(([k, v]) => `<option value="${k}" ${k === sortMode ? "selected" : ""}>${v}</option>`).join("")}</select></label>`;
}

function bindSort() {
  const s = $("#sort");
  if (!s) return;
  s.addEventListener("change", () => {
    sortMode = s.value;
    store.set("sort", sortMode);
    renderResults();
    if (current.offers.length && !current.generic) loadCoupons(current.offers.slice(0, 3).map(o => o.shop));
  });
}
