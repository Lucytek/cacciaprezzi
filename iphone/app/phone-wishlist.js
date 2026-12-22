// Lista desideri e storico dei prezzi tenuti sul telefono.
"use strict";

const MAX_POINTS = 2000;       // punti di storico per prodotto
const SAME_PRICE_PAUSE = 3 * 3600;
const AMAZON_FRESH = 24 * 3600;
const DAY = 86400;

const findItem = (data, id) => data.wishlist.find(w => w.id === +id);
function mustFind(data, id) { const w = findItem(data, id); if (!w) throw new Error("Questo prodotto non è più nella lista."); return w; }
const inWishlist = key => !!phoneData && phoneData.wishlist.some(w => w.key === key);

// Al massimo un punto ogni 3 ore, salvo cambi di prezzo: come sul server.
function addPoint(history, total, shop) {
  const last = history[history.length - 1];
  if (last && nowSeconds() - last.ts < SAME_PRICE_PAUSE && Math.abs(last.total - total) < 0.01) return;
  history.push({ ts: nowSeconds(), total, shop });
  history.splice(0, Math.max(0, history.length - MAX_POINTS));
}

function forScreen(w) {
  const since = nowSeconds() - 90 * DAY, freshAmazon = w.amazon && nowSeconds() - w.checked < AMAZON_FRESH;
  return { ...w, history: w.history.filter(p => p.ts > since), amazon: freshAmazon ? w.amazon : null };
}
function wishItems() {
  if (!phoneData) throw new Error("I tuoi dati non si leggono: scegli qui sopra cosa fare.");
  return [...phoneData.wishlist].sort((a, b) => b.created - a.created || b.id - a.id).map(forScreen);
}

function newItem(key, query, title) {
  return { id: ++lastId, key, query, title, target: null, added_price: null, last_price: null, best_shop: null, best_url: null,
    created: nowSeconds(), checked: 0, why: null, amazon: null, sources: [], history: [] };
}

// Aggiunge il prodotto dei risultati aperti: prezzo e pagine sono già quelli appena trovati.
function addFromResults(r, target) {
  if (!r || !r.best) throw new Error("Nessuna offerta da seguire");
  return changeData(data => {
    let w = data.wishlist.find(x => x.key === r.key);
    if (!w) {
      w = newItem(r.key, r.fallback || r.query, (r.product || {}).name || r.query);
      Object.assign(w, { added_price: r.best.price, history: (r.history || []).map(readPoint) });
      data.wishlist.push(w);
    }
    Object.assign(w, { target, sources: r.sources, last_price: r.best.price, best_shop: r.best.shop, best_url: r.best.url,
      checked: nowSeconds(), why: null, amazon: r.amazon || null });
    addPoint(w.history, r.best.price, r.best.shop);
  });
}

// Prodotto senza offerte: si segue lo stesso, il prezzo arriverà da un prossimo controllo.
function addWithoutPrice(r) {
  return changeData(data => {
    if (data.wishlist.some(x => x.key === r.key)) return;
    data.wishlist.push({ ...newItem(r.key, r.query, r.query), checked: nowSeconds(), why: r.why ? readWhy(r.why) : null });
  });
}

function saveCheck(id, res) {
  return changeData(data => {
    const w = findItem(data, id);
    if (!w) return null;  // tolto dalla lista mentre si controllava
    Object.assign(w, { checked: nowSeconds(), query: res.query, sources: res.sources, amazon: res.amazon, why: res.why ? readWhy(res.why) : null });
    if (res.price != null) {
      if (w.added_price == null) w.added_price = res.price;
      Object.assign(w, { last_price: res.price, best_shop: res.shop, best_url: res.url });
      addPoint(w.history, res.price, res.shop);
    }
    return forScreen(w);
  });
}

// ---------- andamento ----------
function priceStats(points) {
  if (!points.length) return null;
  const vals = points.map(p => p.total), first = vals[0], last = vals[vals.length - 1];
  const low = points.reduce((a, p) => p.total < a.total ? p : a), high = points.reduce((a, p) => p.total > a.total ? p : a);
  const cents = v => Math.round(v * 100) / 100;
  return { min: low.total, min_ts: low.ts, min_shop: low.shop, max: high.total, max_ts: high.ts, first, last, count: vals.length,
    avg: cents(vals.reduce((a, v) => a + v, 0) / vals.length), change: cents(last - first),
    change_pct: first ? Math.round((last - first) / first * 1000) / 10 : 0 };
}

function amazonPart(found, days) {
  const cut = nowSeconds() - days * DAY, before = found.points.filter(p => p.ts < cut), points = found.points.filter(p => p.ts >= cut);
  // Il prezzo valido all'inizio del periodo è l'ultimo rilevato prima: così la linea parte dal bordo.
  if (before.length) points.unshift({ ts: cut, total: before[before.length - 1].total });
  return { points, url: found.url, title: found.title, since: found.points[0].ts, stats: priceStats(points) };
}

const amazonHistories = new Map();  // finché l'app è aperta: cambiare periodo non richiede di nuovo i dati
async function amazonHistory(w) {
  if (!amazonHistories.has(w.key)) amazonHistories.set(w.key, await askServer("amazon-history?q=" + encodeURIComponent(w.title)));
  return amazonHistories.get(w.key);
}

async function priceTrend(id, days) {
  const w = mustFind(phoneData || emptyData(), id), points = w.history.filter(p => p.ts > nowSeconds() - days * DAY);
  const out = { days, points, since: w.history.length ? w.history[0].ts : w.created, stats: priceStats(points) };
  const found = await amazonHistory(w).catch(() => null);  // senza rete resta lo storico del telefono
  if (found) out.amazon = amazonPart(found, days);
  return out;
}
