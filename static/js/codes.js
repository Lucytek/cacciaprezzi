// Sezione Codici: codici sconto confermati di un negozio, da controllare prima di acquistare.
"use strict";

// ---------- negozi pronti da toccare ----------
const SHOPS_REFRESH = 60000;  // i numeri arrivano un po' alla volta: l'elenco aperto si aggiorna da solo
let shopsTimer = null;
async function loadCodeShops() {
  clearTimeout(shopsTimer);
  shopsTimer = setTimeout(() => {
    if (loggedIn && !document.hidden && !$("#view-codici").hidden && !$("#code-shops").hidden) loadCodeShops();
  }, SHOPS_REFRESH);
  const box = $("#code-shops");
  try {
    const r = await api("/api/codes/shops");
    box.innerHTML = r.groups.length ? `<div class="card"><h2>Scegli un negozio</h2>
        ${r.groups.map(g => `<h3 class="shop-group">${esc(g.title)}</h3><div class="chips">${g.shops.map(shopChip).join("")}</div>`).join("")}
        <p class="small muted">Il numero indica i codici confermati; senza numero non ne ho ancora trovati. Se un negozio non c'è, scrivilo qui sopra.</p></div>`
      : `<div class="empty">Scrivi il nome del sito per vedere i suoi codici.</div>`;
  } catch (err) {
    box.innerHTML = `<div class="empty">${esc(err.message)}</div>`;
  }
}

function shopChip(s) {
  const label = s.name + (s.codes === null ? ", nessun codice per ora" : s.codes === 1 ? ", 1 codice" : `, ${s.codes} codici`);
  return `<button class="chip" data-site="${esc(s.name)}" aria-label="${esc(label)}">${esc(s.name)}${s.codes === null ? "" : ` <b class="count">${s.codes}</b>`}</button>`;
}

// ---------- codici di un negozio ----------
function noCodesText(r) {
  if (r.status === "non_disponibile") return "I siti da cui leggo i codici non rispondono o ci hanno chiesto una pausa. Riprova tra qualche ora.";
  if (r.discarded) return `Nessun codice confermato. ${r.discarded === 1 ? "Ne circola 1" : `Ne circolano ${r.discarded}`}, ma senza conferme negli ultimi 14 giorni: non te li propongo.`;
  return "Non ho trovato codici sconto per questo sito.";
}

function renderSiteCodes(r) {
  const similar = r.similar.length ? `<p class="small">Forse cercavi:</p>
    <div class="chips">${r.similar.map(s => `<button class="chip" data-site="${esc(s)}">${esc(s)}</button>`).join("")}</div>` : "";
  const head = `<h2>${esc(r.site || r.shop)}</h2>`;
  const missing = r.missing.length && r.status !== "non_disponibile" ? `<p class="small muted">Ora non risponde: ${esc(r.missing.join(", "))}. Potrebbero esserci altri codici.</p>` : "";
  const partial = r.codes.some(c => !c.code) ? " Dove vedi solo le ultime lettere, il codice intero è sul sito indicato." : "";
  const body = r.codes.length ? `<p class="small muted">Tocca un codice per copiarlo.${partial} Sono codici usati o verificati negli ultimi 14 giorni; alcuni valgono solo per certi prodotti o nuovi clienti.</p>
      ${r.codes.map(couponRow).join("")}` : `<p class="small muted">${noCodesText(r)}</p>`;
  return `<button class="small back" data-back="1">← Tutti i negozi</button><div class="card">${head}${body}${missing}${similar}</div>`;
}

function showCodeShops() {
  codesRequest++;  // annulla una ricerca ancora in corso
  $("#codes").innerHTML = "";
  $("#site").value = "";
  $("#code-shops").hidden = false;
  loadCodeShops();  // i numeri possono essere cambiati
}

let codesRequest = 0;  // se si cercano due siti di fila vale solo l'ultimo
async function searchCodes(site) {
  const box = $("#codes"), request = ++codesRequest;
  $("#code-shops").hidden = true;
  box.innerHTML = `<div class="loading"><div class="spinner"></div>Cerco i codici…</div>`;
  window.scrollTo(0, 0);
  try {
    const r = await api("/api/codes?site=" + encodeURIComponent(site));
    if (request !== codesRequest) return;
    $("#site").value = r.shop;  // un link incollato diventa il nome del negozio
    box.innerHTML = renderSiteCodes(r);
  } catch (err) {
    if (request !== codesRequest) return;
    box.innerHTML = `<div class="empty">${esc(err.message)}</div>`;
    $("#code-shops").hidden = false;
  }
}

$("#codes-form").addEventListener("submit", e => {
  e.preventDefault();
  const site = $("#site").value.trim();
  if (site.length < 2) { toast("Scrivi il nome del sito"); return; }
  $("#site").blur();
  searchCodes(site);
});

$("#view-codici").addEventListener("click", e => {
  if (e.target.closest("[data-back]")) { showCodeShops(); return; }
  const chip = e.target.closest("[data-site]");
  if (chip) { $("#site").value = chip.dataset.site; searchCodes(chip.dataset.site); return; }
  copyCoupon(e);
});
