// Formato del file con i dati: lo stesso per l'app, per "Salva una copia" e per la lista scaricata dalla web app.
"use strict";

const DATA_FORMAT = 1;
let lastId = 0;  // gli id servono solo a schermo: non si riusano, così un controllo in corso non tocca un altro prodotto

const isText = v => typeof v === "string";
const isNumber = v => typeof v === "number" && Number.isFinite(v);
const orNull = (v, ok) => v == null ? null : ok(v) ? v : invalid();
function invalid() { throw new Error("Il file non contiene dati validi di Cacciaprezzi."); }
const need = (v, ok) => ok(v) ? v : invalid();

function readPoint(p) {
  need(p, x => x && isNumber(x.ts) && isNumber(x.total));
  return { ts: p.ts, total: p.total, shop: orNull(p.shop, isText) };
}

function readWhy(w) {
  if (!w) return null;
  const links = (list, ok) => (list || []).filter(ok);
  return { title: need(w.title, isText), text: isText(w.text) ? w.text : "",
    abroad: links(w.abroad, x => x && isText(x.country) && isNumber(x.from)),
    elsewhere: links(w.elsewhere, x => x && isText(x.site) && isText(x.url)) };
}

function readItem(w) {
  need(w, x => x && typeof x === "object");
  return {
    id: ++lastId, key: need(w.key, isText), query: need(w.query, isText), title: need(w.title, isText),
    target: orNull(w.target, isNumber), added_price: orNull(w.added_price, isNumber), last_price: orNull(w.last_price, isNumber),
    best_shop: orNull(w.best_shop, isText), best_url: orNull(w.best_url, isText),
    created: need(w.created, isNumber), checked: need(w.checked ?? 0, isNumber), why: readWhy(w.why),
    amazon: w.amazon && isNumber(w.amazon.price) ? w.amazon : null,
    sources: need(w.sources ?? [], Array.isArray).filter(s => s && isText(s.url) && isText(s.sig)),
    history: need(w.history ?? [], Array.isArray).map(readPoint).sort((a, b) => a.ts - b.ts),
  };
}

// Legge e controlla un file. Se qualcosa non torna si ferma: meglio dirlo che perdere un pezzo di nascosto.
function parseData(text) {
  let d;
  try { d = JSON.parse(text); } catch { invalid(); }
  if (!d || d.app !== "cacciaprezzi" || !Array.isArray(d.wishlist)) invalid();
  if (d.format > DATA_FORMAT) throw new Error("Questo file viene da una versione più nuova: aggiorna l'app e riprova.");
  return { saved: isNumber(d.saved) ? d.saved : 0, wishlist: d.wishlist.map(readItem) };
}

function dataText(data) {
  const wishlist = data.wishlist.map(({ id, ...item }) => item);
  return JSON.stringify({ app: "cacciaprezzi", format: DATA_FORMAT, saved: nowSeconds(), wishlist });
}

const nowSeconds = () => Math.floor(Date.now() / 1000);
const emptyData = () => ({ saved: 0, wishlist: [] });
