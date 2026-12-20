"use strict";
const $ = (s, el = document) => el.querySelector(s);
const eur = n => n == null ? "—" : n.toLocaleString("it-IT", { style: "currency", currency: "EUR" });
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = u => /^https?:\/\//i.test(u || "") ? esc(u) : "#";
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
};

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("show"), 2600);
}

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, credentials: "same-origin", ...opts });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && data.login) { showLogin(); throw new Error("Accesso richiesto"); }
  if (!r.ok) throw new Error(data.error || "Il server non risponde. Riprova.");
  return data;
}

// ---------- accesso ----------
let loggedIn = false;
let me = { username: "", is_admin: false };
function setMe(a) {
  me = { username: a.username || "", is_admin: !!a.is_admin };
  $("#server-card").hidden = !me.is_admin;
  $("#account-name").textContent = me.username ? `Accesso come ${me.username}${me.is_admin ? " (amministratore)" : ""}` : "";
}
function showLogin() {
  loggedIn = false;
  for (const v of ["cerca", "lista", "impostazioni"]) $("#view-" + v).hidden = true;
  $("#view-login").hidden = false;
  $(".tabs").hidden = true;
  $("#page-title").textContent = "Cacciaprezzi";
  setMe({});
  setTimeout(() => ($("#login-user").value ? $("#login-pw") : $("#login-user")).focus(), 50);
}
for (const id of ["#login-user", "#login-pw"]) $(id).addEventListener("input", () => { $("#login-err").textContent = ""; });
$("#login-form").addEventListener("submit", async e => {
  e.preventDefault();
  const user = $("#login-user").value.trim(), pw = $("#login-pw").value;
  if (!user) { $("#login-err").textContent = "Inserisci il nome utente"; $("#login-user").focus(); return; }
  if (!pw) { $("#login-err").textContent = "Inserisci la password"; $("#login-pw").focus(); return; }
  const btn = $("#login-form button");
  btn.disabled = true;
  try {
    const r = await fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: user, password: pw }) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { $("#login-err").textContent = d.error || "Accesso non riuscito"; return; }
    $("#login-pw").value = "";
    setMe(d);
    maybeShowNotes(d);
    loggedIn = true;
    $("#view-login").hidden = true;
    $(".tabs").hidden = false;
    start();
  } finally { btn.disabled = false; }
});

// ---------- navigazione ----------
const TITLES = { cerca: "Cerca", lista: "Lista desideri", impostazioni: "Impostazioni" };
function show(view) {
  if (!loggedIn) return;
  if (!TITLES[view]) view = "cerca";
  $("#view-login").hidden = true;
  for (const v of Object.keys(TITLES)) $("#view-" + v).hidden = v !== view;
  document.querySelectorAll(".tab").forEach(t => t.classList.toggle("on", t.dataset.view === view));
  $("#page-title").textContent = TITLES[view];
  if (view === "lista") loadWishlist();
  if (view === "impostazioni") loadSettings();
}
window.addEventListener("hashchange", () => show(location.hash.slice(1).split("-")[0]));

// ---------- ricerca ----------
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
      // Un link Amazon diventa il nome del prodotto: è quello che si salva tra le recenti.
      if (/https?:\/\//i.test(q) && current.query) $("#q").value = current.query;
      addRecent(/https?:\/\//i.test(q) ? current.query || q : q);
      renderRecent();
    }
    renderResults();
    if (current.offers.length && !current.generic) loadCoupons(current.offers.slice(0, 3).map(o => o.shop));
  } catch (err) {
    box.innerHTML = `<div class="empty">${esc(err.message)}</div>`;
  }
}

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

function sorted(offers) {
  const a = [...offers];
  if (sortMode === "cheap") a.sort((x, y) => x.total - y.total);
  else if (sortMode === "dear") a.sort((x, y) => y.total - x.total);
  else if (sortMode === "rating") a.sort((x, y) => (y.shop_rating ?? 0) * Math.min((y.shop_ratings ?? 0) / 30, 1) - (x.shop_rating ?? 0) * Math.min((x.shop_ratings ?? 0) / 30, 1) || x.total - y.total);
  else a.sort((x, y) => y.score - x.score);
  return a;
}

function optionRow(o, i) {
  return `<button class="option" data-opt="${i}">
    ${o.image ? `<img src="${safeUrl(o.image)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span class="noimg"></span>`}
    <span class="option-body">
      <span class="option-name">${esc(o.name)}</span>
      ${o.desc ? `<span class="small muted option-desc">${esc(o.desc.replace(/^[\s,]+/, ""))}</span>` : ""}
      <span class="small">${o.price_from != null ? `da <b>${eur(o.price_from)}</b>` : ""}${o.offers ? ` · ${o.offers} offerte` : ""}</span>
    </span>
    <svg aria-hidden="true" viewBox="0 0 24 24" class="chev"><path d="m9 6 6 6-6 6"/></svg>
  </button>`;
}

function sortedOptions(opts) {
  // Conserva l'indice originale: serve al tocco per sapere quale modello è stato scelto.
  const a = opts.map((o, i) => [o, i]);
  const p = o => o.price_from ?? (sortMode === "dear" ? -Infinity : Infinity);
  if (sortMode === "cheap") a.sort((x, y) => p(x[0]) - p(y[0]));
  else if (sortMode === "dear") a.sort((x, y) => p(y[0]) - p(x[0]));
  return a;  // "Migliore"/"affidabile": ordine di popolarità
}

function optionsBlock(r, title) {
  return `<div class="card" id="options"><h3>${title}</h3>
    <div class="small muted" style="margin-bottom:6px">Tocca un modello per confrontare tutti i negozi.</div>
    ${sortedOptions(r.options).map(([o, i]) => optionRow(o, i)).join("")}</div>`;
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

// Riquadro "Controllo AI": cosa ha verificato e scartato l'AI locale del server.
function aiNote(a) {
  if (!a) return "";
  const icon = `<svg aria-hidden="true" viewBox="0 0 24 24" class="ai-ico"><path d="M12 3l1.8 4.6L18 9.4l-4.2 1.8L12 16l-1.8-4.8L6 9.4l4.2-1.8z"/><path d="M19 15l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/></svg>`;
  if (a.status === "occupato" || a.status === "non_disponibile") {
    return `<div class="ai-note muted small">${icon}<span>Controllo AI non disponibile in questo momento: risultati filtrati con le regole normali.</span></div>`;
  }
  if (!a.removed || !a.removed.length) {
    return a.checked ? `<div class="ai-note small">${icon}<span>Controllo AI: ${a.checked} ${a.checked === 1 ? "offerta dubbia verificata" : "offerte dubbie verificate"}, sono il prodotto cercato.</span></div>` : "";
  }
  const n = a.removed.length;
  return `<details class="ai-note small">
    <summary>${icon}<span>Controllo AI: ${n === 1 ? "esclusa 1 offerta" : `escluse ${n} offerte`} che non ${n === 1 ? "era" : "erano"} il prodotto cercato</span></summary>
    ${a.removed.map(x => `<div class="ai-removed"><span>${esc(x.title)}</span><span class="muted">${esc(x.shop)} · ${eur(x.total)}</span></div>`).join("")}
    <div class="muted" style="margin-top:6px">L'AI gira sul tuo server: confronta marca, modello, variante e capacità. Può sbagliare, soprattutto con titoli molto generici.</div>
  </details>`;
}

// Perché una ricerca non ha offerte: riquadro con il motivo, i paesi fuori UE e i siti non leggibili.
function whyBox(w) {
  if (!w) return "";
  const rows = (w.abroad || []).map(c => `<a class="why-row" href="${safeUrl(c.url)}" target="_blank" rel="noopener noreferrer">
      <span>eBay · ${esc(c.country)} (${c.count})</span><span>da ${eur(c.from)}</span></a>`).join("");
  return `<div class="why" role="status">
      <h3>${esc(w.title)}</h3><p>${esc(w.text)}</p>
      ${rows ? `<div class="why-rows">${rows}</div><div class="why-note">Comprando fuori UE paghi anche IVA (22%) ed eventuale dogana all'arrivo.</div>` : ""}
    </div>` + whySites(w);
}

function whySites(w) {
  const sites = (w && w.elsewhere) || [];
  if (!sites.length) return "";
  return `<div class="why-sites">Compare anche su<br>${sites.map(s =>
      `<a href="${safeUrl(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.site)}</a>`).join("")}
    <div class="small" style="margin-top:4px">Questi siti non permettono di leggere i prezzi in automatico.</div></div>`;
}

// Versione breve per la lista desideri.
function whyLine(w) {
  if (!w) return `<div class="why-line">Nessun prezzo ancora: al prossimo controllo lo cerco.</div>`;
  const where = (w.abroad || []).length ? ` (${w.abroad.map(c => c.country).join(", ")})` : "";
  return `<div class="why-line">Nessun prezzo: ${esc(w.title.charAt(0).toLowerCase() + w.title.slice(1))}${esc(where)}</div>`;
}

// Prezzo Amazon di adesso rispetto a quello abituale (mediana degli ultimi 30 giorni visti dall'app).
function amazonLine(a) {
  if (!a) return "";
  const link = `<a href="${safeUrl(a.url)}" target="_blank" rel="noopener noreferrer">Amazon ${eur(a.price)}</a>`;
  if (a.deal) return `<div class="small" style="margin-top:4px"><span class="badge good">Sconto Amazon −${a.pct}%</span>${link} · di solito ${eur(a.usual)}${a.lowest ? " · minimo degli ultimi 30 giorni" : ""}</div>`;
  const note = a.usual == null ? `imparo il prezzo abituale: ${a.days} ${a.days === 1 ? "giorno" : "giorni"} su ${a.min_days}`
    : a.pct <= -5 ? `più caro del solito (${eur(a.usual)})` : "prezzo abituale, nessuno sconto";
  return `<div class="small muted" style="margin-top:4px">${link} · ${note}</div>`;
}

function renderResults() {
  const r = current, box = $("#results");
  const opts = r.options || [];
  if (!r.offers.length) {
    // Nessuna offerta: si spiega il motivo invece di un semplice "niente".
    const why = r.why || { title: "Nessuna offerta trovata", text: "Prova a scrivere marca e modello, ad esempio “Samsung 990 EVO Plus 2TB”." };
    box.innerHTML = whyBox(why) +
      (r.in_wishlist ? `<div class="small muted" style="margin-bottom:12px">È già nella tua lista desideri: ti avviso quando compare un'offerta.</div>`
        : `<button id="why-follow" style="width:100%;margin-bottom:12px">Avvisami quando si trova in Italia o nell'UE</button>`) +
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
    return;
  }
  if (r.generic) {
    // Ricerca generica: prima si sceglie il modello.
    box.innerHTML = sortControl() + optionsBlock(r, `Scegli un modello (${opts.length})`) +
      (r.offers.length ? `<details class="card"><summary>Offerte trovate per prodotti diversi (${r.offers.length})</summary>${sorted(r.offers).map(offerRow).join("")}</details>` : "");
    bindOptions(r);
    bindSort();
    return;
  }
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
        ${p.image ? `<img src="${safeUrl(p.image)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}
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
    <div class="small muted">Ti avviso a ogni calo di prezzo; con un obiettivo anche quando scende sotto quella cifra. Ora: ${eur(cheapest)}.</div>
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

async function loadCoupons(shops) {
  const box = $("#coupons");
  if (!box) return;
  try {
    const res = await api("/api/coupons?" + shops.map(s => "shop=" + encodeURIComponent(s)).join("&"));
    if (!$("#coupons")) return;
    const any = res.some(x => x.codes.length);
    const down = res.length && res.every(x => x.status === "non_disponibile");
    const day = d => { try { return new Date(d).toLocaleDateString("it-IT", { day: "numeric", month: "short" }); } catch { return d; } };
    const codeRow = c => `<div class="coupon">
        <button class="code" data-code="${esc(c.code)}" aria-label="Copia il codice ${esc(c.code)}">${esc(c.code)}</button>
        <span class="small">${c.discount ? `<b>${esc(c.discount)}</b> ` : ""}${esc(c.desc || "")}</span>
        <span class="small muted">${c.verified ? `Funzionava il ${esc(day(c.verified))}` : "Non verificato"}${c.used ? ` · usato ${c.used} volte` : ""} · ${esc(c.source)}</span>
      </div>`;
    const shopMsg = x => x.status === "non_disponibile" ? "Fonti dei codici non raggiungibili in questo momento"
      : "Nessun codice pubblico per questo negozio";
    $("#coupons").innerHTML = `<h3>Codici sconto</h3>
      ${down ? `<div class="small muted">Le fonti dei codici sconto non rispondono in questo momento (succede se riceviamo troppe richieste). Riprova tra una mezz'ora con “Aggiorna”.</div>`
      : res.map(x => `<div class="offer" style="display:block"><div class="row between"><span class="shop">${esc(x.shop)}</span>
          <a class="small" href="${safeUrl(x.source_url || x.search_url)}" target="_blank" rel="noopener noreferrer">${x.source_url ? "Tutti i codici" : "Cerca altri"}</a></div>
        ${x.codes.length ? x.codes.map(codeRow).join("") : `<div class="small muted" style="margin-top:4px">${shopMsg(x)}</div>`}</div>`).join("")}
      ${down ? "" : `<div class="small muted" style="margin-top:6px">${any ? "Tocca un codice per copiarlo. La data indica l'ultimo utilizzo riuscito segnalato: provalo comunque alla cassa." : "Non ho trovato codici pubblici per questi negozi."}</div>`}`;
    $("#coupons").addEventListener("click", async e => {
      const b = e.target.closest("[data-code]");
      if (!b) return;
      try { await navigator.clipboard.writeText(b.dataset.code); toast("Codice copiato"); } catch { toast(b.dataset.code); }
    });
  } catch {
    if ($("#coupons")) $("#coupons").innerHTML = `<h3>Codici sconto</h3><div class="small muted">Ricerca codici non riuscita.</div>`;
  }
}

// ---------- lista desideri ----------
async function loadWishlist() {
  const box = $("#wishlist");
  box.innerHTML = `<div class="loading"><div class="spinner"></div>Carico la lista…</div>`;
  try {
    const items = await api("/api/wishlist");
    if (!items.length) {
      box.innerHTML = `<div class="empty"><h2>La tua lista è vuota</h2>Cerca un prodotto e tocca “Aggiungi ai desideri”: ti avviso quando il prezzo scende.<br><br><a href="#cerca"><button class="primary">Cerca un prodotto</button></a></div>`;
      return;
    }
    box.innerHTML = items.map(w => {
      const diff = w.last_price != null && w.added_price != null ? w.last_price - w.added_price : 0;
      const hit = w.target != null && w.last_price != null && w.last_price <= w.target;
      return `<div class="card" id="lista-${w.id}">
        <div class="product">
          ${w.image ? `<img src="${safeUrl(w.image)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}
          <div style="flex:1;min-width:0">
            <h3>${esc(w.title)}</h3>
            ${w.last_price == null ? whyLine(w.why) : `<div class="row between"><span class="price">${eur(w.last_price)}</span>
              ${diff < -0.009 ? `<span class="badge good">−${eur(-diff)}</span>` : diff > 0.009 ? `<span class="badge bad">+${eur(diff)}</span>` : `<span class="badge">invariato</span>`}</div>`}
            <div class="small muted">${esc(w.best_shop || "")}${w.target != null ? ` · obiettivo ${eur(w.target)}` : ""}${hit ? " · obiettivo raggiunto" : ""}</div>
            ${amazonLine(w.amazon)}
          </div>
        </div>
        ${sparkline(w.history)}
        <div class="small muted">Controllato ${new Date(w.checked * 1000).toLocaleString("it-IT", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</div>
        <div class="row gap wrap" style="margin-top:8px">
          ${w.best_url ? `<a href="${safeUrl(w.best_url)}" target="_blank" rel="noopener noreferrer"><button class="small primary">Vai al negozio</button></a>` : ""}
          <button class="small" data-act="open" data-q="${esc(w.query)}">Confronta</button>
          <button class="small" data-act="trend" data-id="${w.id}" aria-expanded="false">Andamento</button>
          <button class="small" data-act="target" data-id="${w.id}" data-t="${w.target ?? ""}">Obiettivo</button>
          <button class="small" data-act="del" data-id="${w.id}" aria-label="Rimuovi ${esc(w.title)}">Rimuovi</button>
        </div>
        <div id="tr-${w.id}"></div>
        <div id="tf-${w.id}"></div>
      </div>`;
    }).join("");
    const id = location.hash.match(/lista-(\d+)/);
    if (id && $("#lista-" + id[1])) $("#lista-" + id[1]).scrollIntoView({ block: "center" });
  } catch (err) {
    box.innerHTML = `<div class="empty">${esc(err.message)}</div>`;
  }
}

// ---------- importazione da Amazon ----------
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

// ---------- andamento prezzo ----------
const PERIODS = [[30, "30 giorni"], [180, "6 mesi"], [365, "1 anno"]];
const fmtDay = ts => new Date(ts * 1000).toLocaleDateString("it-IT", { day: "numeric", month: "short" });

// series: [{pts, cls, area}] – la prima serie è quella principale (punti min/max).
function trendChart(series, days) {
  const W = 320, H = 150, L = 4, R = 4, T = 12, B = 22;
  const now = Date.now() / 1000, t0 = now - days * 86400;
  const all = series.flatMap(s => s.pts.map(p => p.total));
  let lo = Math.min(...all), hi = Math.max(...all);
  const pad = (hi - lo) * 0.15 || hi * 0.05 || 1;
  lo -= pad; hi += pad;
  const x = ts => L + ((Math.max(ts, t0) - t0) / (now - t0)) * (W - L - R);
  const y = v => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  // Linea a gradini: il prezzo resta quello fino al rilevamento successivo, poi prosegue fino a oggi.
  const path = pts => {
    let d = "";
    pts.forEach((p, i) => {
      const px = x(p.ts).toFixed(1), py = y(p.total).toFixed(1);
      d += i === 0 ? `M${px} ${py}` : ` H${px} V${py}`;
    });
    return d + ` H${x(now).toFixed(1)}`;
  };
  const main = series[0].pts;
  const minP = main.reduce((a, p) => (p.total < a.total ? p : a));
  const maxP = main.reduce((a, p) => (p.total > a.total ? p : a));
  const grid = [0.25, 0.5, 0.75].map(f => `<line x1="${L}" x2="${W - R}" y1="${(T + f * (H - T - B)).toFixed(1)}" y2="${(T + f * (H - T - B)).toFixed(1)}" class="grid"/>`).join("");
  return `<svg class="trend" viewBox="0 0 ${W} ${H}" role="img" aria-label="Andamento del prezzo negli ultimi ${days} giorni: minimo ${eur(minP.total)}, massimo ${eur(maxP.total)}">
    ${grid}
    ${series.filter(s => s.area).map(s => `<path d="${path(s.pts)} V${H - B} H${x(s.pts[0].ts).toFixed(1)} Z" class="area"/>`).join("")}
    ${series.map(s => `<path d="${path(s.pts)}" class="${s.cls}"/>`).join("")}
    <circle cx="${x(minP.ts).toFixed(1)}" cy="${y(minP.total).toFixed(1)}" r="4" class="dot-min"/>
    <circle cx="${x(maxP.ts).toFixed(1)}" cy="${y(maxP.total).toFixed(1)}" r="4" class="dot-max"/>
    <text x="${L}" y="${H - 6}" class="axis">${fmtDay(t0)}</text>
    <text x="${W - R}" y="${H - 6}" class="axis" text-anchor="end">oggi</text>
  </svg>`;
}

function statsBox(s, label) {
  const up = s.change > 0.009, down = s.change < -0.009;
  return `<div class="stats">
    <div><span class="small muted">Minimo${label}</span><b class="good-t">${eur(s.min)}</b><span class="small muted">${fmtDay(s.min_ts)}${s.min_shop ? " · " + esc(s.min_shop) : ""}</span></div>
    <div><span class="small muted">Massimo${label}</span><b class="bad-t">${eur(s.max)}</b><span class="small muted">${fmtDay(s.max_ts)}</span></div>
    <div><span class="small muted">Media</span><b>${eur(s.avg)}</b><span class="small muted">${s.count} rilevamenti</span></div>
    <div><span class="small muted">Variazione</span><b class="${down ? "good-t" : up ? "bad-t" : ""}">${up ? "+" : ""}${eur(s.change)}</b><span class="small muted">${up ? "+" : ""}${s.change_pct}% nel periodo</span></div>
  </div>`;
}

async function loadTrend(id, days) {
  const box = $("#tr-" + id);
  if (!box) return;
  box.innerHTML = `<div class="loading"><div class="spinner"></div>Carico l'andamento…</div>`;
  try {
    const h = await api(`/api/wishlist/${id}/history?days=${days}`);
    const tabs = `<div class="chips period" role="group" aria-label="Periodo">${PERIODS.map(([d, l]) =>
      `<button class="chip ${d === h.days ? "on" : ""}" data-act="period" data-id="${id}" data-days="${d}" aria-pressed="${d === h.days}">${l}</button>`).join("")}</div>`;
    const sinceDays = Math.max(1, Math.round((Date.now() / 1000 - h.since) / 86400));
    const note = sinceDays < h.days
      ? `<div class="small muted">Prezzi registrati dal ${fmtDay(h.since)} (da ${sinceDays} ${sinceDays === 1 ? "giorno" : "giorni"}), ogni ${h.check_hours} ore. Il grafico si completa col passare del tempo.</div>` : "";
    const refresh = `<button class="small" data-act="check" data-id="${id}" style="margin-top:8px">Aggiorna ora</button>`;
    const amz = h.amazon && h.amazon.points.length >= 2 ? h.amazon : null;
    const mine = h.points.length >= 2 ? h.points : null;
    if (amz) {
      // Storico passato disponibile: linea piena = Amazon.it, tratteggiata = miglior prezzo trovato dall'app.
      const series = [{ pts: amz.points, cls: "line", area: true }];
      if (h.points.length) series.push({ pts: h.points, cls: "line2" });
      box.innerHTML = `<div class="trendbox">${tabs}
        ${trendChart(series, h.days)}
        <div class="legend small"><span><i class="lg lg1"></i>Prezzo Amazon.it</span>${h.points.length ? `<span><i class="lg lg2"></i>Miglior prezzo trovato dall'app</span>` : ""}</div>
        ${statsBox(amz.stats, " Amazon")}
        ${h.stats ? `<div class="small" style="margin-bottom:6px">Oggi il miglior prezzo tra tutti i negozi è <b>${eur(h.stats.last)}</b>.</div>` : ""}
        <div class="small muted">Storico Amazon.it dal ${new Date(amz.since * 1000).toLocaleDateString("it-IT", { month: "short", year: "numeric" })}, fonte <a href="${safeUrl(amz.url)}" target="_blank" rel="noopener noreferrer">tracciaprezzo.it</a>.</div>
        ${refresh}</div>`;
      return;
    }
    if (!mine) {
      box.innerHTML = `<div class="trendbox">${tabs}
        <div class="small" style="margin:8px 0">Non ho trovato uno storico pubblico dei prezzi passati per questo prodotto (c'è solo per i prodotti venduti su Amazon.it).
        ${h.points.length ? `Il primo prezzo registrato dall'app è ${eur(h.points[0].total)} del ${fmtDay(h.points[0].ts)}.` : ""}
        Da ora il prezzo viene salvato ogni ${h.check_hours} ore, quindi il grafico si riempirà nei prossimi giorni.</div>${refresh}</div>`;
      return;
    }
    box.innerHTML = `<div class="trendbox">${tabs}
      ${trendChart([{ pts: mine, cls: "line", area: true }], h.days)}
      ${statsBox(h.stats, "")}
      ${note}${refresh}</div>`;
  } catch (err) {
    box.innerHTML = `<div class="small muted">${esc(err.message)}</div>`;
  }
}

$("#wishlist").addEventListener("click", async e => {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  const id = b.dataset.id;
  if (b.dataset.act === "open") {
    location.hash = "#cerca";
    $("#q").value = b.dataset.q;
    runSearch(b.dataset.q);
  } else if (b.dataset.act === "trend") {
    const box = $("#tr-" + id);
    const open = b.getAttribute("aria-expanded") === "true";
    b.setAttribute("aria-expanded", String(!open));
    b.classList.toggle("on", !open);
    if (open) { box.innerHTML = ""; return; }
    loadTrend(id, store.get("trendDays", 30));
  } else if (b.dataset.act === "period") {
    store.set("trendDays", +b.dataset.days);
    loadTrend(id, +b.dataset.days);
  } else if (b.dataset.act === "check") {
    b.disabled = true; b.textContent = "Aggiorno…";
    try {
      const r = await api(`/api/wishlist/${id}/check`, { method: "POST" });
      toast(r.price != null ? `Prezzo attuale ${eur(r.price)}${r.notified ? " · notifica inviata" : ""}` : r.why ? r.why.title : "Nessuna offerta trovata ora");
      loadWishlist();
    } catch (err) { toast(err.message); b.disabled = false; b.textContent = "Aggiorna ora"; }
  } else if (b.dataset.act === "del") {
    if (!confirm("Rimuovere dalla lista desideri? Lo storico prezzi resta salvato.")) return;
    await api(`/api/wishlist/${id}`, { method: "DELETE" }).catch(() => {});
    toast("Rimosso");
    loadWishlist();
  } else if (b.dataset.act === "target") {
    const box = $("#tf-" + id);
    box.innerHTML = `<form class="target-form" novalidate><input type="number" inputmode="decimal" step="0.01" min="0" value="${esc(b.dataset.t)}" placeholder="Prezzo obiettivo" aria-label="Prezzo obiettivo in euro"><button class="primary" type="submit">Salva</button></form><div class="err"></div>`;
    const f = box.querySelector("form"), inp = f.querySelector("input"), er = box.querySelector(".err");
    inp.addEventListener("input", () => { er.textContent = ""; });
    f.addEventListener("submit", async ev => {
      ev.preventDefault();
      const v = inp.value.trim().replace(",", ".");
      if (v && (isNaN(+v) || +v <= 0)) { er.textContent = "Inserisci un importo valido"; return; }
      await api(`/api/wishlist/${id}`, { method: "PATCH", body: JSON.stringify({ target: v || null }) });
      toast(v ? "Obiettivo salvato" : "Obiettivo rimosso");
      loadWishlist();
    });
    inp.focus();
  }
});

// ---------- notifiche ----------
const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent);
const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
const pushSupported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

function b64ToBytes(b64) {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, c => c.charCodeAt(0));
}

async function enablePush() {
  if (!pushSupported) { toast(isIOS && !standalone ? "Apri l'app dall'icona sulla Home per attivare le notifiche" : "Questo browser non supporta le notifiche"); return false; }
  const perm = await Notification.requestPermission();
  if (perm !== "granted") { toast("Notifiche non autorizzate"); return false; }
  const reg = await swReady();
  if (!reg) { toast("Notifiche non disponibili in questo browser"); return false; }
  const { key } = await api("/api/push/key");
  let sub = await reg.pushManager.getSubscription();
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(key) });
  await api("/api/push/subscribe", { method: "POST", body: JSON.stringify(sub.toJSON()) });
  toast("Notifiche attive");
  return true;
}

function maybeAskPush() {
  if (pushSupported && Notification.permission === "default" && !store.get("pushAsked", false)) {
    store.set("pushAsked", true);
    setTimeout(() => { if (confirm("Vuoi ricevere una notifica quando il prezzo scende?")) enablePush().then(loadSettingsStatus); }, 400);
  }
}

function swReady(ms = 4000) {
  return Promise.race([navigator.serviceWorker.ready, new Promise(r => setTimeout(() => r(null), ms))]);
}

async function loadSettingsStatus() {
  const st = $("#push-status");
  $("#ios-hint").hidden = !(isIOS && !standalone);
  if (!pushSupported) { st.textContent = isIOS && !standalone ? "Aggiungi l'app alla schermata Home per usare le notifiche." : "Questo browser non supporta le notifiche."; return; }
  if (Notification.permission === "denied") { st.textContent = "Notifiche bloccate: riattivale dalle impostazioni del browser."; return; }
  const reg = await swReady();
  if (!reg) { st.textContent = "Notifiche non disponibili: apri l'app dall'indirizzo https:// di Tailscale."; return; }
  const sub = await reg.pushManager.getSubscription();
  st.textContent = Notification.permission === "denied" ? "Notifiche bloccate: riattivale dalle impostazioni del browser."
    : sub ? "Attive su questo dispositivo." : "Non attive su questo dispositivo.";
  $("#push-enable").hidden = !!sub;
}

async function loadSettings() {
  loadSettingsStatus();
  if (!me.is_admin) return;
  try {
    const h = await api("/api/health");
    const aiTxt = !h.ai ? "" : !h.ai.enabled ? " · Controllo AI spento" : h.ai.ok ? ` · Controllo AI attivo (${h.ai.model})` : ` · Controllo AI non raggiungibile (${h.ai.model})`;
    const ebTxt = !h.ebay ? "" : !h.ebay.configured ? " · eBay non configurato" : h.ebay.error ? ` · eBay: errore (${h.ebay.error})` : " · eBay attivo";
    $("#health").textContent = `Attivo · RAM massima usata ${h.max_ram_mb} MB · ${h.users} account · ${h.wishlist} prodotti seguiti in totale · controllo ogni ${h.check_hours} ore${aiTxt}${ebTxt}`;
  } catch { $("#health").textContent = "Server non raggiungibile"; }
}

$("#push-enable").addEventListener("click", () => enablePush().then(loadSettingsStatus));
$("#push-test").addEventListener("click", async () => {
  try { const r = await api("/api/push/test", { method: "POST" }); toast(r.sent ? "Notifica di prova inviata" : "Nessun dispositivo iscritto: attiva prima le notifiche"); }
  catch (err) { toast(err.message); }
});

// ---------- note di aggiornamento ----------
let notesLastFocus = null;
function openNotes() {
  notesLastFocus = document.activeElement;
  $("#notes").hidden = false;
  document.body.style.overflow = "hidden";
  $("#notes-x").focus();
}
function closeNotes() {
  if ($("#notes").hidden) return;
  $("#notes").hidden = true;
  document.body.style.overflow = "";
  // Segnata come letta sul server: non ricompare né qui né sugli altri dispositivi dell'utente.
  fetch("/api/notes/seen", { method: "POST" }).catch(() => {});
  if (notesLastFocus && notesLastFocus.focus) notesLastFocus.focus();
}
function maybeShowNotes(a) {
  if (a && a.version) document.querySelectorAll(".notes-ver, .app-ver").forEach(e => { e.textContent = a.version; });
  if (a && a.show_notes) setTimeout(openNotes, 400);
}
$("#notes-x").addEventListener("click", closeNotes);
$("#notes-ok").addEventListener("click", closeNotes);
$("#notes").addEventListener("click", e => { if (e.target.id === "notes") closeNotes(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") closeNotes(); });
$("#notes-open").addEventListener("click", e => { e.preventDefault(); openNotes(); });

$("#logout").addEventListener("click", async () => {
  if (!confirm("Uscire da questo dispositivo? Dovrai reinserire la password.")) return;
  await fetch("/api/logout", { method: "POST" }).catch(() => {});
  showLogin();
});

// ---------- avvio ----------
function start() {
  renderRecent();
  show(location.hash.slice(1).split("-")[0] || "cerca");
  const qp = new URLSearchParams(location.search).get("q");
  if (qp && !current) { $("#q").value = qp; runSearch(qp); }
}

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
fetch("/api/auth", { credentials: "same-origin" }).then(r => r.json()).then(a => {
  if (a.logged) { setMe(a); loggedIn = true; start(); maybeShowNotes(a); }
  else {
    showLogin();
    if (!a.configured) $("#login-err").textContent = "Nessun account creato sul server.";
  }
}).catch(() => { $("#results").innerHTML = ""; toast("Server non raggiungibile"); showLogin(); });
