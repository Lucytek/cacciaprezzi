"""Lista desideri: elenco, modifiche, ricontrollo e andamento del prezzo."""
import time

from aiohttp import web

from .. import db, ebay, search, signed_urls
from ..cached_search import do_search
from ..config import CHECK_HOURS
from ..wish_check import amazon_history_for, check_item
from .account import me
from .body import read_object

EXPORT_DAYS = 730


def _my_item(req):
    return db.wish_get(int(req.match_info["id"]), me(req)["id"])


async def api_wish_list(req):
    items = db.wish_list(me(req)["id"])
    for w in items:
        w["history"] = db.history(w["key"], 90)
        w["amazon"] = db.amazon_info(w["key"])
    return web.json_response(items)


async def api_wish_export(req):
    """La propria lista in un file: è lo stesso formato che l'app iPhone legge con "Ripristina"."""
    fields = ("key", "query", "title", "target", "added_price", "last_price", "best_shop", "best_url", "created", "checked", "why")
    items = [{**{f: w[f] for f in fields}, "sources": signed_urls.sign(w["urls"]), "history": db.history(w["key"], EXPORT_DAYS)}
             for w in db.wish_list(me(req)["id"])]
    name = time.strftime("cacciaprezzi-lista-%Y-%m-%d.json")
    return web.json_response({"app": "cacciaprezzi", "format": 1, "saved": db.now(), "wishlist": items},
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


async def api_wish_add(req):
    body = await read_object(req)
    q = (body.get("query") or "").strip()
    if not q:
        return web.json_response({"error": "Ricerca mancante"}, status=400)
    res = await do_search(q, url=body.get("url") or None)
    if not res["offers"]:
        return web.json_response({"error": "Nessuna offerta da seguire"}, status=400)
    best = search.cheapest_reliable(res["offers"])
    p = res.get("product") or {}
    target = body.get("target")
    try:
        target = float(target) if target not in (None, "") else None
    except (TypeError, ValueError):
        return web.json_response({"error": "Obiettivo non valido"}, status=400)
    urls = list(dict.fromkeys(res["sources"]))
    db.wish_add(me(req)["id"], res["key"], q, p.get("name") or q, p.get("image"), urls,
                best["total"], ebay.persist_shop(best["shop"]), best["url"], target)
    return web.json_response({"ok": True})


async def api_wish_patch(req):
    w = _my_item(req)
    if not w:
        return web.json_response({"error": "Non trovato"}, status=404)
    body = await read_object(req)
    t = body.get("target")
    try:
        db.wish_update(w["id"], target=float(t) if t not in (None, "") else None)
    except (TypeError, ValueError):
        return web.json_response({"error": "Obiettivo non valido"}, status=400)
    return web.json_response({"ok": True})


async def api_wish_delete(req):
    w = _my_item(req)
    if w:
        db.wish_delete(w["id"])
    return web.json_response({"ok": True})


async def api_wish_check(req):
    w = _my_item(req)
    if not w:
        return web.json_response({"error": "Non trovato"}, status=404)
    return web.json_response(await check_item(w))


async def api_wish_history(req):
    """Andamento del prezzo di un prodotto della lista: punti e statistiche per 30 giorni, 6 mesi o 1 anno."""
    w = _my_item(req)
    if not w:
        return web.json_response({"error": "Non trovato"}, status=404)
    try:
        days = int(req.query.get("days", "30"))
    except ValueError:
        days = 30
    days = days if days in (30, 180, 365) else 30
    pts = db.history(w["key"], days)
    first = db.history(w["key"], 3650)
    out = {"days": days, "points": pts, "since": first[0]["ts"] if first else w["created"],
           "created": w["created"], "check_hours": CHECK_HOURS, "stats": stats(pts)}
    # Storico passato: prezzi Amazon.it pubblicati da tracciaprezzo.it (se il prodotto c'è).
    amz = await amazon_history_for(w)
    if amz and amz["points"]:
        cut = time.time() - days * 86400
        apts = [p for p in amz["points"] if p["ts"] >= cut]
        # Il prezzo valido all'inizio del periodo è l'ultimo rilevato prima: così la linea parte dal bordo.
        before = [p for p in amz["points"] if p["ts"] < cut]
        if before:
            apts = [{"ts": int(cut), "total": before[-1]["total"]}] + apts
        out["amazon"] = {"points": apts, "url": amz["url"], "title": amz["title"],
                         "since": amz["points"][0]["ts"], "stats": stats(apts)}
    return web.json_response(out)


def stats(pts):
    if not pts:
        return None
    vals = [p["total"] for p in pts]
    lo = min(pts, key=lambda p: p["total"])
    hi = max(pts, key=lambda p: p["total"])
    return {"min": lo["total"], "min_ts": lo["ts"], "min_shop": lo.get("shop"), "max": hi["total"], "max_ts": hi["ts"],
            "avg": round(sum(vals) / len(vals), 2), "first": vals[0], "last": vals[-1], "count": len(vals),
            "change": round(vals[-1] - vals[0], 2),
            "change_pct": round((vals[-1] - vals[0]) / vals[0] * 100, 1) if vals[0] else 0}
