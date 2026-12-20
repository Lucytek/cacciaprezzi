// Importazione della lista desideri di Amazon.
"use strict";

let impMode = "link", impItems = [];
$("#imp-open").addEventListener("click", () => {
  const box = $("#import"), open = box.hidden;
  box.hidden = !open;
  $("#imp-open").setAttribute("aria-expanded", String(open));
  $("#imp-open").textContent = open ? "Chiudi importazione" : "Importa da Amazon";
  if (open) (impMode === "link" ? $("#imp-url") : $("#imp-lines")).focus();
});
$("#import").addEventListener("click", e => {
  const b = e.target.closest("[data-imp-mode]");
  if (!b) return;
  impMode = b.dataset.impMode;
  document.querySelectorAll("[data-imp-mode]").forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", String(x === b)); });
  $("#imp-link").hidden = impMode !== "link";
  $("#imp-text").hidden = impMode !== "text";
  $("#imp-err").textContent = "";
});
for (const id of ["#imp-url", "#imp-lines"]) $(id).addEventListener("input", () => { $("#imp-err").textContent = ""; });

$("#imp-read").addEventListener("click", async () => {
  const value = impMode === "link" ? $("#imp-url").value.trim() : $("#imp-lines").value.trim();
  if (!value) { $("#imp-err").textContent = impMode === "link" ? "Incolla il link della lista" : "Incolla almeno un prodotto"; return; }
  if (impMode === "link" && !/^https?:\/\/\S*amazon\./i.test(value)) { $("#imp-err").textContent = "Il link deve essere di Amazon, ad esempio https://www.amazon.it/hz/wishlist/ls/…"; return; }
  const btn = $("#imp-read");
  btn.disabled = true; btn.textContent = "Leggo e cerco i prezzi…";
  $("#imp-res").innerHTML = `<div class="loading"><div class="spinner"></div>Può richiedere qualche secondo per prodotto…</div>`;
  try {
    const r = await api("/api/import/parse", { method: "POST", body: JSON.stringify({ mode: impMode, value }) });
    impItems = r.items;
    const n = impItems.length;
    $("#imp-res").innerHTML = `
      <div class="small muted" style="margin:10px 0 4px">Trovati ${n} ${n === 1 ? "prodotto" : "prodotti"}. Scegli quali aggiungere:</div>
      ${impItems.map((it, i) => `<label class="imp-row">
        <input type="checkbox" data-i="${i}" ${it.found && !it.in_wishlist ? "checked" : ""} ${it.in_wishlist ? "disabled" : ""}>
        <span class="imp-name">${esc(it.name)}${it.name !== it.input ? `<span class="small muted">da “${esc(it.input)}”</span>` : ""}${it.approx ? `<span class="small warn-t">Verifica che sia il modello giusto (capacità o variante)</span>` : ""}</span>
        <span class="small ${it.found ? "good-t" : "muted"}">${it.in_wishlist ? "già in lista" : it.found ? (it.price_from != null ? "da " + eur(it.price_from) : "trovato") : "non trovato"}</span>
      </label>`).join("")}
      ${r.unknown && r.unknown.length ? `<div class="small muted" style="margin-top:6px">Non riconosciuti (incolla il nome al posto del link): ${r.unknown.map(esc).join(" · ")}</div>` : ""}
      <div class="small muted" style="margin-top:6px">I prodotti “non trovati” si possono aggiungere lo stesso: il server li cercherà al primo controllo.</div>
      <div class="err" id="imp-err2"></div>
      <button class="primary" id="imp-add" style="width:100%;margin-top:10px">Aggiungi alla lista</button>`;
    $("#imp-res").querySelectorAll("input[type=checkbox]").forEach(c => c.addEventListener("change", () => { $("#imp-err2").textContent = ""; }));
    $("#imp-add").addEventListener("click", importAdd);
  } catch (err) {
    $("#imp-res").innerHTML = "";
    $("#imp-err").textContent = err.message;
  } finally {
    btn.disabled = false; btn.textContent = "Leggi i prodotti";
  }
});

async function importAdd() {
  const sel = [...$("#imp-res").querySelectorAll("input[type=checkbox]:checked")].map(c => impItems[+c.dataset.i]);
  if (!sel.length) { $("#imp-err2").textContent = "Seleziona almeno un prodotto"; return; }
  const b = $("#imp-add");
  b.disabled = true; b.textContent = "Aggiungo…";
  try {
    const r = await api("/api/import/add", { method: "POST", body: JSON.stringify({ items: sel }) });
    $("#imp-res").innerHTML = `<div class="ai-note small" style="margin-top:10px">Aggiunti ${r.added} ${r.added === 1 ? "prodotto" : "prodotti"}. Il server li controllerà nei prossimi minuti e poi ogni 6 ore, come gli altri.</div>`;
    $("#imp-url").value = ""; $("#imp-lines").value = "";
    loadWishlist();
    maybeAskPush();
  } catch (err) {
    $("#imp-err2").textContent = err.message;
    b.disabled = false; b.textContent = "Aggiungi alla lista";
  }
}
