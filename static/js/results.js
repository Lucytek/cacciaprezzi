// Risultati di una ricerca: offerte, scelta del modello, aggiunta ai desideri.
"use strict";

function sparkline(points, h = 56) {
  if (!points || points.length < 2) return "";
  const w = 300, vals = points.map(p => p.total);
  const min = Math.min(...vals), max = Math.max(...vals), span = max - min || 1;
  const t0 = points[0].ts, tspan = points[points.length - 1].ts - t0 || 1;
  const xy = points.map(p => [((p.ts - t0) / tspan) * w, h - 4 - ((p.total - min) / span) * (h - 8)]);
  const d = xy.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Andamento prezzo da ${eur(max)} a ${eur(min)}"><path class="area" d="${d} L${w} ${h} L0 ${h} Z"/><path d="${d}"/></svg>`;
}

function offerRow(o) {
  const rating = o.feedback_pct != null
    ? `★ ${String(o.feedback_pct).replace(".", ",")}%${o.shop_ratings ? ` (${o.shop_ratings.toLocaleString("it-IT")} feedback)` : ""}`
    : o.shop_rating != null ? `★ ${o.shop_rating.toFixed(1)}${o.shop_ratings ? ` (${o.shop_ratings})` : ""}` : "senza voto";
  const ship = o.shipping_known ? (o.total > o.price ? `incl. ${eur(o.total - o.price)} spedizione` : "spedizione gratuita") : "spedizione da verificare";
  return `<div class="offer">
    <div>
      <div class="shop">${esc(o.shop)}${o.via === "eBay" ? ` <span class="badge ebay">eBay</span>` : ""} <span class="badge ${o.region === "extra-UE" ? "bad" : o.region === "UE" ? "warn" : ""}">${esc(o.region === "?" ? "web" : o.region)}</span></div>
      <div class="meta">${rating} · ${ship}${o.delivery ? " · " + esc(o.delivery) : ""}</div>
      ${o.notes.map(n => `<div class="note">${esc(n)}</div>`).join("")}
    </div>
    <div style="text-align:right">
      <div class="price-sm">${eur(o.total)}</div>
      <a class="small" href="${safeUrl(o.url)}" target="_blank" rel="noopener noreferrer">Apri</a>
    </div>
  </div>`;
}

function optionRow(o, i) {
  return `<button class="option" data-opt="${i}">
    ${photo(o.image) || (NATIVE ? "" : `<span class="noimg"></span>`)}
    <span class="option-body">
      <span class="option-name">${esc(o.name)}</span>
      ${o.desc ? `<span class="small muted option-desc">${esc(o.desc.replace(/^[\s,]+/, ""))}</span>` : ""}
      <span class="small">${o.price_from != null ? `da <b>${eur(o.price_from)}</b>` : ""}${o.offers ? ` · ${o.offers} offerte` : ""}</span>
    </span>
    <svg aria-hidden="true" viewBox="0 0 24 24" class="chev"><path d="m9 6 6 6-6 6"/></svg>
  </button>`;
}

function optionsBlock(r, title) {
  return `<div class="card" id="options"><h3>${title}</h3>
    <div class="small muted" style="margin-bottom:6px">Tocca un modello per confrontare tutti i negozi.</div>
    ${sortedOptions(r.options).map(([o, i]) => optionRow(o, i)).join("")}</div>`;
}

function bindOptions(r) {
  const box = $("#options");
  if (!box) return;
  box.addEventListener("click", e => {
    const b = e.target.closest("[data-opt]");
    if (!b) return;
    const o = r.options[+b.dataset.opt];
    $("#q").value = o.name;
    runSearch(o.name, false, o.url);
  });
}

function renderResults() {
  const r = current;
  renderByType(r);
  $("#results").insertAdjacentHTML("afterbegin", barcodeNote(r.barcode));
}

function renderByType(r) {
  if (!r.offers.length) renderNoOffers(r);
  else if (r.generic) renderGeneric(r);
  else renderOffers(r);
}

// Nessuna offerta: si spiega il motivo invece di un semplice "niente".
function renderNoOffers(r) {
  const box = $("#results"), opts = r.options || [];
  const why = r.why || { title: "Nessuna offerta trovata", text: "Prova a scrivere marca e modello, ad esempio “Samsung 990 EVO Plus 2TB”." };
  box.innerHTML = whyBox(why) +
    (r.in_wishlist ? `<div class="small muted" style="margin-bottom:12px">${alertText("È già nella tua lista desideri: ti avviso quando compare un'offerta.", "È già nella tua lista desideri: la ricontrollo quando apri l'app.")}</div>`
      : `<button id="why-follow" style="width:100%;margin-bottom:12px">${alertText("Avvisami quando si trova in Italia o nell'UE", "Aggiungi ai desideri e ricontrolla")}</button>`) +
    (opts.length ? sortControl() + optionsBlock(r, `Modelli simili (${opts.length})`) : "");
  const f = $("#why-follow");
  if (f) f.addEventListener("click", async () => {
    f.disabled = true;
    try {
      await api("/api/import/add", { method: "POST", body: JSON.stringify({ items: [{ name: r.query }] }) });
      f.textContent = "Aggiunto alla lista desideri";
      r.in_wishlist = true;
    } catch (err) { toast(err.message); f.disabled = false; }
  });
  if (opts.length) { bindOptions(r); bindSort(); }
}

// Ricerca generica: prima si sceglie il modello.
function renderGeneric(r) {
  const box = $("#results"), opts = r.options || [];
  box.innerHTML = sortControl() + optionsBlock(r, `Scegli un modello (${opts.length})`) +
    (r.offers.length ? `<details class="card"><summary>Offerte trovate per prodotti diversi (${r.offers.length})</summary>${sorted(r.offers).map(offerRow).join("")}</details>` : "");
  bindOptions(r);
  bindSort();
}

function renderOffers(r) {
  const box = $("#results"), opts = r.options || [];
  const p = r.product || {};
  const list = sorted(r.offers);
  // Con "dal più alto" il riquadro in evidenza resta sul prezzo più basso; sotto, tutte le offerte dalla più cara.
  const showTop = sortMode !== "dear";
  const top = showTop ? list[0] : sorted(r.offers.slice()).at(-1), rest = showTop ? list.slice(1) : list;
  const adv = r.advice || {};
  const evs = (adv.events || []).filter(e => e.days >= 0).slice(0, 2);
  box.innerHTML = `
    <div class="card">
      <div class="product">
        ${photo(p.image)}
        <div>
          <h2>${esc(p.name || r.query)}</h2>
          <div class="small muted">${p.rating ? `★ ${p.rating} su ${p.rating_count} recensioni · ` : ""}${r.shops_count} negozi in ${r.seconds}s${r.cached ? " · risultato recente" : ""}</div>
          ${amazonLine(r.amazon)}
        </div>
      </div>
    </div>
    <div class="verdict ${esc(adv.verdict || "neutro")}">${adv.verdict === "compra" ? "Buon momento per comprare. " : adv.verdict === "aspetta" ? "Valuta di aspettare. " : ""}${esc(adv.text || "")}</div>
    ${sortControl()}
    <div class="card best">
      <div class="row between"><span class="badge good">${sortMode === "best" ? `Punteggio ${top.score}/100` : sortMode === "rating" ? "Negozio più votato" : "Prezzo più basso"}</span><span class="small muted">${r.offers.length} offerte confrontate</span></div>
      ${offerRow(top)}
      <div class="row gap wrap" style="margin-top:8px">
        <a href="${safeUrl(top.url)}" target="_blank" rel="noopener noreferrer"><button class="primary">Vai al negozio</button></a>
        <button id="wish-btn" ${r.in_wishlist ? "disabled" : ""}>${r.in_wishlist ? "Già nei desideri" : "Aggiungi ai desideri"}</button>
        ${canShare ? `<button id="share-btn">Condividi</button>` : ""}
      </div>
      <div id="wish-form"></div>
    </div>
    ${r.fallback ? `<div class="ai-note muted small">Con il nome completo non c'erano offerte: questi risultati sono per “${esc(r.fallback)}”. Controlla che sia il prodotto giusto.</div>` : ""}
    ${aiNote(r.ai)}
    ${r.history && r.history.length > 1 ? `<div class="card"><h3>Andamento prezzo</h3>${sparkline(r.history)}
      <div class="small muted">Minimo ${eur(adv.min)} · media ${eur(adv.avg)} · ${adv.points} rilevamenti</div></div>` : ""}
    ${evs.length ? `<div class="card small">${evs.map(e => `<div>${esc(e.name)}: ${e.days === 0 ? "oggi" : `tra ${e.days} giorni`}</div>`).join("")}</div>` : ""}
    <div class="card" id="coupons"><h3>Codici sconto</h3><div class="small muted">Cerco codici per i negozi migliori…</div></div>
    ${rest.length ? `<div class="card"><h3>${showTop ? `Altre offerte (${rest.length})` : `Tutte le offerte, dalla più cara (${rest.length})`}</h3>${rest.map(offerRow).join("")}</div>` : ""}
    ${opts.length ? optionsBlock(r, `Altri modelli simili (${opts.length})`) : ""}
    <div class="row between small muted" style="margin:4px 0 12px">
      <span>Prezzi con spedizione per l'Italia, IVA inclusa.</span>
      <button class="small" id="refresh">Aggiorna</button>
    </div>`;
  bindSort();
  $("#refresh").addEventListener("click", () => runSearch(r.query, true, r.url));
  bindOptions(r);
  const sb = $("#share-btn");
  if (sb) sb.addEventListener("click", () => shareText(p.name || r.query, `${p.name || r.query}: ${eur(top.total)} da ${top.shop}, spedizione ${top.shipping_known ? "inclusa" : "da verificare"}`, top.url));
  const wb = $("#wish-btn");
  if (wb && !r.in_wishlist) wb.addEventListener("click", () => showWishForm(r));
}

function showWishForm(r) {
  const cheapest = Math.min(...r.offers.map(o => o.total));
  $("#wish-form").innerHTML = `
    <form class="target-form" novalidate>
      <input type="number" inputmode="decimal" step="0.01" min="0" name="target" placeholder="Prezzo obiettivo (facoltativo)" aria-label="Prezzo obiettivo in euro">
      <button class="primary" type="submit">Salva</button>
    </form>
    <div class="small muted">${alertText("Ti avviso a ogni calo di prezzo; con un obiettivo anche quando scende sotto quella cifra.", "Il prezzo si aggiorna quando apri l'app: nella lista vedi quanto è sceso e se ha raggiunto l'obiettivo.")} Ora: ${eur(cheapest)}.</div>
    <div class="err" id="wish-err"></div>`;
  const f = $("#wish-form form"), input = f.target;
  input.addEventListener("input", () => { $("#wish-err").textContent = ""; });
  f.addEventListener("submit", async e => {
    e.preventDefault();
    const v = input.value.trim().replace(",", ".");
    if (v && (isNaN(+v) || +v <= 0)) { $("#wish-err").textContent = "Inserisci un importo valido, ad esempio 250"; return; }
    const btn = f.querySelector("button");
    btn.disabled = true;
    try {
      await api("/api/wishlist", { method: "POST", body: JSON.stringify({ query: r.query, url: r.url || null, target: v || null }) });
      r.in_wishlist = true;
      toast("Aggiunto alla lista desideri");
      renderResults();
      maybeAskPush();
    } catch (err) {
      $("#wish-err").textContent = err.message;
      btn.disabled = false;
    }
  });
  input.focus();
}
