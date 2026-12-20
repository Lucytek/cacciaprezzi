"""Importazione della lista desideri di Amazon."""
import asyncio

from aiohttp import web

from .. import db, importer, search
from ..wish_check import check_new
from .account import me
from .body import read_object


async def api_import_parse(req):
    """Legge la lista Amazon (link) o le righe incollate e propone i prodotti abbinati su Idealo."""
    try:
        body = await req.json()
    except Exception:
        body = {}
    mode = "link" if body.get("mode") == "link" else "text"
    try:
        res = await importer.parse(mode, str(body.get("value") or "")[:8000])
    except importer.ImportError_ as e:
        return web.json_response({"error": str(e)}, status=400)
    keys = db.wish_keys(me(req)["id"])
    for it in res["items"]:
        it["in_wishlist"] = search.query_key(it["name"]) in keys
    return web.json_response(res)


async def api_import_add(req):
    """Aggiunge alla lista i prodotti scelti. Il prezzo vero arriva al primo controllo automatico (subito)."""
    body = await read_object(req)
    uid = me(req)["id"]
    keys = db.wish_keys(uid)
    added, new_ids = 0, []
    for it in (body.get("items") or [])[:importer.MAX_ITEMS]:
        name = str(it.get("name") or "").strip()[:120]
        url = it.get("url") if search.is_idealo_product(it.get("url")) else None
        if len(name) < 3:
            continue
        key = search.query_key(name)
        if key in keys:
            continue
        price = it.get("price_from")
        price = float(price) if isinstance(price, (int, float)) else None
        db.wish_add(uid, key, name, name, it.get("image") if str(it.get("image") or "").startswith("https://") else None,
                    [url] if url else [], price, "", url or "", None)
        w = next((x for x in db.wish_list(uid) if x["key"] == key), None)
        if w:
            db.wish_update(w["id"], checked=0)  # così il controllo automatico lo prende al primo giro
        keys.add(key)
        added += 1
        if w:
            new_ids.append(w["id"])
    if new_ids:
        # Primo controllo subito, in sottofondo: così il prezzo (o il motivo per cui manca) arriva in pochi minuti.
        asyncio.create_task(check_new(new_ids))
    return web.json_response({"added": added})
