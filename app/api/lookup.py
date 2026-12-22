"""Ricerca di un prodotto e codici sconto."""
from aiohttp import web

from .. import barcode, codes, db, importer, search
from ..cached_search import do_search
from .account import me


async def product_name(text, before_network=lambda: None):
    """Il nome da cercare: un link Amazon o un codice a barre diventano il nome del prodotto.
    Restituisce (nome, codice a barre letto o None); ValueError con il messaggio per chi cerca.
    before_network viene chiamata prima di interrogare altri siti: serve a contare il lavoro."""
    if len(text) < 2:
        raise ValueError("Scrivi almeno 2 caratteri")
    link = importer.extract_url(text)
    if link:
        # Link Amazon (anche corto, amzn.eu/d/…) incollato nella ricerca: si cerca il prodotto per nome.
        if not importer.is_amazon(link):
            raise ValueError("Incolla un link Amazon oppure scrivi il nome del prodotto.")
        before_network()
        async with search.new_session() as s:
            name = await importer.name_from_link(s, link)
        if not name:
            raise ValueError("Non riesco a leggere il prodotto da questo link Amazon. Scrivi il nome del prodotto.")
        return name[:120], None
    if barcode.is_barcode(text):
        # Si cerca per nome, che i comparatori trovano molto meglio del numero.
        if not barcode.is_known(text):
            before_network()
        name = await barcode.name_from_barcode(text)
        return (name or text)[:120], {"code": text, "name": name}
    return text[:120], None


async def api_search(req):
    try:
        q, scanned = await product_name((req.query.get("q") or "").strip())
    except ValueError as e:
        return web.json_response({"error": str(e)}, status=400)
    res = await do_search(q, force=req.query.get("refresh") == "1", url=req.query.get("url") or None)
    return web.json_response({**res, "barcode": scanned, "in_wishlist": res["key"] in db.wish_keys(me(req)["id"]),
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
