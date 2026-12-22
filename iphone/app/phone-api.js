// Le schermate sono le stesse della web app e chiedono dati ad api(): qui si risponde dal telefono,
// e si chiede al server solo ciò che il telefono non può fare (leggere negozi e codici sconto).
"use strict";

const SERVER = "INDIRIZZO_SERVER";  // lo scrive prepara.js: nel repository l'indirizzo non c'è
const SERVER_TIMEOUT = 90000;

// "stop": inutile insistere adesso con altri prodotti (senza rete, limite raggiunto, servizio in pausa).
function serverError(text, stop) { return Object.assign(new Error(text), { stop }); }

async function askServer(path, body) {
  const abort = new AbortController(), timer = setTimeout(() => abort.abort(), SERVER_TIMEOUT);
  const opts = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
  try {
    const r = await fetch(SERVER + "/api/phone/" + path, { ...opts, credentials: "omit", signal: abort.signal });
    const data = await r.json().catch(() => null);
    if (!r.ok) throw serverError((data && data.error) || "Il servizio non risponde. Riprova più tardi.", r.status === 429 || r.status >= 502);
    return data;
  } catch (err) {
    if (err.name === "AbortError") throw serverError("Il servizio ci mette troppo. Riprova tra poco.");
    if (err instanceof TypeError) throw serverError(navigator.onLine ? "Il servizio non è raggiungibile. Riprova più tardi." : "Sei senza rete.", true);
    throw err;
  } finally { clearTimeout(timer); }
}

async function checkPrice(id) {
  const w = mustFind(phoneData || emptyData(), id);
  return { item: await saveCheck(id, await askServer("check", { query: w.query, sources: w.sources })) };
}

const ROUTES = [
  ["GET", /^\/api\/search\?(.*)$/, async ([, query]) => { const r = await askServer("search?" + query); return { ...r, in_wishlist: inWishlist(r.key) }; }],
  ["GET", /^\/api\/(coupons|codes)(\/shops)?(\?.*)?$/, ([path]) => askServer(path.slice("/api/".length))],
  ["GET", /^\/api\/wishlist$/, () => wishItems()],
  ["POST", /^\/api\/wishlist$/, (_, body) => addFromResults(current, body.target == null ? null : +body.target)],
  ["PATCH", /^\/api\/wishlist\/(\d+)$/, ([, id], body) => changeData(d => { mustFind(d, id).target = body.target == null ? null : +body.target; })],
  ["DELETE", /^\/api\/wishlist\/(\d+)$/, ([, id]) => changeData(d => { d.wishlist = d.wishlist.filter(w => w.id !== +id); })],
  ["POST", /^\/api\/wishlist\/(\d+)\/check$/, async ([, id]) => { const { item } = await checkPrice(id); return { price: item && item.why ? null : item && item.last_price, why: item && item.why }; }],
  ["GET", /^\/api\/wishlist\/(\d+)\/history\?days=(\d+)$/, ([, id, days]) => priceTrend(id, +days)],
  ["POST", /^\/api\/import\/add$/, () => addWithoutPrice(current)],
];

async function phoneApi(path, opts = {}) {
  for (const [method, pattern, answer] of ROUTES) {
    const m = method === (opts.method || "GET") && path.match(pattern);
    if (m) return answer(m, opts.body ? JSON.parse(opts.body) : null);
  }
  throw new Error("Funzione non disponibile");
}
