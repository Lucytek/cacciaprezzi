"""Indirizzi usati dall'app iPhone, senza account: solo ricerche e prezzi, nessun dato di chi la usa.

Chiunque può chiamarli, quindi ogni richiesta passa dai limiti di limits.py.
"""
import os

from aiohttp import web

from .. import auth, cached_search, codes, db, ebay, limits, phone_check, search, signed_urls
from ..config import PHONE_API as PREFIX
from ..wish_check import amazon_history_for
from .body import read_object
from .lookup import api_code_shops, product_name

# L'app dell'App Store ha i file sul telefono e chiama il server da questo indirizzo.
IPHONE_ORIGIN = os.environ.get("ORIGINE_IPHONE", "capacitor://localhost")
ENABLED = os.environ.get("APP_IPHONE", "accesa") == "accesa"
REFRESH_AFTER = 5 * 60  # "Aggiorna" non rilegge i negozi se il risultato ha meno di 5 minuti


def _error(text, status, **headers):
    return web.json_response({"error": text}, status=status, headers=headers)


async def _answer(req, handler):
    if req.method == "OPTIONS":
        return web.Response(status=204)
    if not ENABLED:
        return _error("Il servizio è in pausa. La tua lista resta sul telefono.", 503)
    try:
        limits.spend("richieste", auth.client_ip(req))
        return await handler(req)
    except limits.TooMany as e:
        return _error(str(e), 429, **{"Retry-After": str(e.wait)})
    except web.HTTPException as e:  # anche gli errori devono arrivare all'app, non solo le risposte giuste
        return e


@web.middleware
async def phone_mw(req, handler):
    if not req.path.startswith(PREFIX):
        return await handler(req)
    resp = await _answer(req, handler)
    if req.headers.get("Origin") == IPHONE_ORIGIN:
        resp.headers.update({"Access-Control-Allow-Origin": IPHONE_ORIGIN, "Access-Control-Allow-Methods": "GET, POST",
                             "Access-Control-Allow-Headers": "Content-Type", "Access-Control-Max-Age": "86400"})
    resp.headers["Vary"] = "Origin"
    return resp


class Work:
    """Il lavoro sui siti dei negozi: si conta una volta sola per richiesta, e solo se serve davvero."""
    def __init__(self, req):
        self.ip, self.counted = auth.client_ip(req), False

    def start(self):
        if not self.counted:
            limits.spend("ricerche", self.ip)
            self.counted = True


async def api_search(req):
    work = Work(req)
    try:
        q, scanned = await product_name((req.query.get("q") or "").strip()[:2000], work.start)
    except ValueError as e:
        return _error(str(e), 400)
    url = req.query.get("url")
    url = url if search.is_idealo_product(url) else None
    max_age = REFRESH_AFTER if req.query.get("refresh") == "1" else cached_search.CACHE_TTL
    if not cached_search.cached(q, url, max_age):
        work.start()
    async with limits.slots:
        res = await cached_search.do_search(q, url=url, max_age=max_age, check_name=True)
    return web.json_response({**res, "sources": signed_urls.sign(res["sources"]), "barcode": scanned,
                              "best": phone_best(res["offers"]),
                              "amazon": None if res.get("generic") else db.amazon_info(res["key"])})


def phone_best(offers):
    """L'offerta da segnare nella lista del telefono, scelta come per la web app."""
    best = search.cheapest_reliable(offers)
    return {"price": best["total"], "shop": ebay.persist_shop(best["shop"]), "url": best["url"]} if best else None


async def api_check(req):
    body = await read_object(req)
    q = str(body.get("query") or "").strip()[:120]
    if len(q) < 2:
        return _error("Prodotto mancante", 400)
    urls = signed_urls.verified(body.get("sources"))
    ready = phone_check.cached(q, urls)
    if ready:
        return web.json_response(ready)
    Work(req).start()
    async with limits.slots:
        return web.json_response(await phone_check.check(q, urls))


async def api_amazon_history(req):
    """Storico passato di Amazon.it, se tracciaprezzo.it ha il prodotto."""
    q = (req.query.get("q") or "").strip()[:120]
    if len(q) < 2:
        return _error("Prodotto mancante", 400)
    item = {"key": "iphone:" + search.query_key(q), "title": q, "query": q}
    Work(req).start()
    async with limits.slots:
        found = await amazon_history_for(item)
    return web.json_response(found if found and found["points"] else None)


def _may_read_codes(req):
    ip = auth.client_ip(req)
    return lambda: limits.allowed("codici", ip)  # oltre il limite si mostrano i codici già salvati


async def api_coupons(req):
    shops = [s[:100] for s in req.query.getall("shop", []) if s][:3]
    return web.json_response(await codes.coupons(shops, _may_read_codes(req)))


async def api_codes(req):
    site = (req.query.get("site") or "").strip()[:300]
    res = await codes.shop_codes(site, _may_read_codes(req)) if len(site) >= 2 else None
    return web.json_response(res) if res else _error("Scrivi il nome del sito, per esempio zalando.it", 400)


ROUTES = [
    web.get(PREFIX + "search", api_search),
    web.post(PREFIX + "check", api_check),
    web.get(PREFIX + "amazon-history", api_amazon_history),
    web.get(PREFIX + "coupons", api_coupons),
    web.get(PREFIX + "codes", api_codes),
    web.get(PREFIX + "codes/shops", api_code_shops),
]
