"""Ricerca di un prodotto e codici sconto."""
from aiohttp import web

from .. import codes, db, importer, search
from ..cached_search import do_search
from .account import me


async def api_search(req):
    q = (req.query.get("q") or "").strip()
    if len(q) < 2:
        return web.json_response({"error": "Scrivi almeno 2 caratteri"}, status=400)
    link = importer.extract_url(q)
    if link:
        # Link Amazon (anche corto, amzn.eu/d/…) incollato nella ricerca: si cerca il prodotto per nome.
        if not importer.is_amazon(link):
            return web.json_response({"error": "Incolla un link Amazon oppure scrivi il nome del prodotto."}, status=400)
        async with search.new_session() as s:
            name = await importer.name_from_link(s, link)
        if not name:
            return web.json_response({"error": "Non riesco a leggere il prodotto da questo link Amazon. "
                                               "Scrivi il nome del prodotto."}, status=400)
        q = name
    res = await do_search(q[:120], force=req.query.get("refresh") == "1", url=req.query.get("url") or None)
    return web.json_response({**res, "in_wishlist": res["key"] in db.wish_keys(me(req)["id"]),
                              "amazon": None if res.get("generic") else db.amazon_info(res["key"])})


async def api_coupons(req):
    shops = [s for s in req.query.getall("shop", []) if s][:3]
    return web.json_response(await codes.coupons(shops))


async def api_codes(req):
    """Sezione Codici: i codici confermati di un sito."""
    site = (req.query.get("site") or "").strip()[:300]  # può essere un link intero
    res = await codes.shop_codes(site) if len(site) >= 2 else None
    if not res:
        return web.json_response({"error": "Scrivi il nome del sito, per esempio zalando.it"}, status=400)
    return web.json_response(res)


async def api_code_shops(req):
    """Negozi già pronti da scegliere nella sezione Codici."""
    return web.json_response(codes.ready_shops())
