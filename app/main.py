"""Server web dell'app: API + file dell'interfaccia. Un solo processo, pochi MB."""
import asyncio
import gc
import json
import logging
import os
import resource
import time
from collections import OrderedDict
from pathlib import Path

from aiohttp import web

from . import advice, ai, auth, db, ebay, importer, push, search

STATIC = Path(__file__).resolve().parent.parent / "static"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8787"))
CHECK_HOURS = float(os.environ.get("CHECK_HOURS", "6"))
CACHE_TTL = 30 * 60
CACHE_MAX = 40
DROP_MIN = 0.01  # notifica se il prezzo scende almeno dell'1%

log = logging.getLogger("prezzi")
_cache: "OrderedDict[str, tuple[float, dict]]" = OrderedDict()
_locks: dict = {}


def _cache_get(k):
    v = _cache.get(k)
    if v and time.time() - v[0] < CACHE_TTL:
        _cache.move_to_end(k)
        return v[1]
    _cache.pop(k, None)
    return None


def _cache_put(k, val):
    _cache[k] = (time.time(), val)
    while len(_cache) > CACHE_MAX:
        _cache.popitem(last=False)


async def do_search(q, force=False, url=None):
    """Risultati condivisi tra utenti (sono dati di mercato); la cache evita ricerche ripetute."""
    key = search.query_key(q)
    ckey = key + "|" + (url or "")
    if not force:
        hit = _cache_get(ckey)
        if hit:
            return {**hit, "cached": True}
    lock = _locks.setdefault(ckey, asyncio.Lock())
    async with lock:
        if not force:
            hit = _cache_get(ckey)
            if hit:
                return {**hit, "cached": True}
        res = await search.search(q, url)
        short = search.short_query(q) if not url and not res["offers"] and not res.get("generic") else None
        if short:
            # Nome lungo senza offerte: si riprova con marca e modello. I risultati restano legati alla ricerca
            # originale (stessa lista desideri e storico), ma l'app dice con quale nome li ha trovati.
            alt = await search.search(short)
            if alt["offers"] and not alt.get("generic"):
                res = {**alt, "query": q, "key": res["key"], "fallback": short}
        cheapest = search.cheapest_reliable(res["offers"])
        if res.get("generic"):
            # Ricerca generica (es. "RAM DDR5"): le offerte sono di modelli diversi,
            # il loro prezzo minimo non è lo storico di un prodotto. Non si salva e non si danno consigli.
            res["history"] = []
            res["advice"] = advice.advise([], None)
            res["advice"]["text"] = "Scegli un modello per vedere andamento del prezzo e consiglio."
        else:
            if cheapest:
                db.record_price(key, cheapest["total"], ebay.persist_shop(cheapest["shop"]), res["shops_count"])
            res["history"] = db.history(key)
            res["advice"] = advice.advise(res["history"][:-1] if res["history"] else [],
                                          cheapest["total"] if cheapest else None)
        res["url"] = url
        _cache_put(ckey, res)
        _locks.pop(ckey, None)
        gc.collect()
        return res


def me(req):
    return req["user"]


# ---------- API ----------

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
    return web.json_response(await search.coupons(shops))


async def api_wish_list(req):
    items = db.wish_list(me(req)["id"])
    for w in items:
        w["history"] = db.history(w["key"], 90)
        w["amazon"] = db.amazon_info(w["key"])
    return web.json_response(items)


async def api_wish_add(req):
    body = await req.json()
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
    body = await req.json()
    uid = me(req)["id"]
    keys = db.wish_keys(uid)
    added, new_ids = 0, []
    for it in (body.get("items") or [])[:importer.MAX_ITEMS]:
        name = str(it.get("name") or "").strip()[:120]
        url = it.get("url") if search._is_idealo_product(it.get("url")) else None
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


async def check_new(ids):
    for wid in ids:
        try:
            w = db.wish_get(wid)
            if w and not w["checked"]:
                await check_item(w)
        except Exception:
            log.exception("primo controllo prodotto aggiunto")
        await asyncio.sleep(5)


def _my_item(req):
    return db.wish_get(int(req.match_info["id"]), me(req)["id"])


async def api_wish_patch(req):
    w = _my_item(req)
    if not w:
        return web.json_response({"error": "Non trovato"}, status=404)
    body = await req.json()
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


_amz_cache: dict = {}
AMZ_TTL = 6 * 3600
AMZ_RETRY_DAYS = 7  # se il prodotto non è su tracciaprezzo.it, si riprova a cercarlo dopo una settimana


async def amazon_history_for(w):
    hit = _amz_cache.get(w["key"])
    if hit and time.time() - hit[0] < (AMZ_TTL if hit[1] else 1800):
        return hit[1]
    src = db.ext_source_get(w["key"])
    url = src["url"] if src else None
    if src is None or (not url and db.now() - src["checked"] > AMZ_RETRY_DAYS * 86400):
        url, reached = await search.find_tracciaprezzo(w["title"] or w["query"])
        if not url and w["query"] != w["title"]:
            url, reached2 = await search.find_tracciaprezzo(w["query"])
            reached = reached or reached2
        # "Non trovato" si ricorda solo se i motori hanno risposto davvero (se erano bloccati si riprova).
        if url or reached:
            db.ext_source_set(w["key"], url)
    res = await search.amazon_history(url) if url else None
    _amz_cache[w["key"]] = (time.time(), res)
    return res


async def api_push_key(req):
    return web.json_response({"key": push.public_key()})


async def api_push_sub(req):
    sub = await req.json()
    if not sub.get("endpoint"):
        return web.json_response({"error": "Iscrizione non valida"}, status=400)
    db.sub_add(sub, me(req)["id"])
    return web.json_response({"ok": True})


async def api_push_test(req):
    n = await push.send(me(req)["id"], "Notifiche attive",
                        "Riceverai un avviso quando un prodotto della lista scende di prezzo.", "/#lista")
    return web.json_response({"sent": n})


async def api_health(req):
    if not me(req)["is_admin"]:
        return web.json_response({"error": "Solo per l'amministratore"}, status=403)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    return web.json_response({"ok": True, "max_ram_mb": rss, "cache": len(_cache),
                              "wishlist": db.wish_count(), "users": len(auth.list_users()),
                              "check_hours": CHECK_HOURS, "ai": await ai.status(), "ebay": ebay.status()})


# ---------- controllo periodico lista desideri ----------

async def check_item(w):
    why = None
    if not w["urls"]:
        # Prodotto importato senza pagine note: prima ricerca completa per trovarle
        # (con il nome accorciato, se è un titolo lunghissimo copiato da Amazon).
        q = importer.short_name(w["query"]) if len(w["query"].split()) > 9 or "," in w["query"] else w["query"]
        res = await do_search(q)
        why = res.get("why")
        if res.get("fallback") and res.get("sources"):
            # Trovato solo con marca e modello: da ora i ricontrolli usano quel nome, altrimenti
            # le offerte (es. di negozi esteri) verrebbero scartate perché non contengono il nome completo.
            w["query"] = res["fallback"]
            db.wish_update(w["id"], query=w["query"])
        if res.get("sources"):
            w["urls"] = list(dict.fromkeys(res["sources"]))
            db.wish_update(w["id"], urls=json.dumps(w["urls"]))
            if not w.get("image") and (res.get("product") or {}).get("image"):
                db.wish_update(w["id"], image=res["product"]["image"])
    best, amz_offer, idealo_read = await search.recheck(w["urls"], w["query"])
    fields = {"checked": db.now()}
    result = {"id": w["id"], "price": None, "notified": False}
    if amz_offer:
        db.amazon_record(w["key"], amz_offer["total"], amz_offer["url"])
    elif idealo_read:
        db.amazon_record(w["key"], None, None)  # se Idealo non ha risposto non si può dire che manchi
    amz = db.amazon_info(w["key"]) if amz_offer else None
    amz_text = ""
    if amz and amz["deal"]:
        if w["amz_notified"] is None or amz["price"] <= w["amz_notified"] * (1 - DROP_MIN):
            amz_text = f"Amazon {_eur(amz['price'])}, di solito {_eur(amz['usual'])} (−{amz['pct']}%)"
    elif amz and amz["usual"]:
        fields["amz_notified"] = None  # sconto finito: il prossimo si annuncia di nuovo
    if not best and w["urls"] and not why:
        why = {"code": "esaurito", "title": "Nessuna offerta disponibile ora",
               "text": "I negozi che lo vendevano non lo hanno disponibile in questo momento.",
               "abroad": [], "elsewhere": [], "partial": False}
    fields["why"] = None if best else json.dumps(why) if why else None
    result["why"] = None if best else why
    if best:
        price = best["total"]
        shop = ebay.persist_shop(best["shop"])
        db.record_price(w["key"], price, shop, 0)
        fields.update(last_price=price, best_shop=shop, best_url=best["url"])
        result["price"] = price
        ref = w["notified_price"] or w["last_price"] or price
        dropped = price <= ref * (1 - DROP_MIN)
        hit_target = w["target"] is not None and price <= w["target"] and (w["notified_price"] or 1e12) > w["target"]
        if dropped or hit_target:
            diff = ref - price
            body = f"Ora {price:.2f} € su {shop}"
            if diff > 0:
                body += f" (−{diff:.2f} €)"
            if hit_target:
                body += " · obiettivo raggiunto"
            if amz_text:
                body += f" · {amz_text}"
            await push.send(w["user_id"], f"Prezzo sceso: {w['title'][:60]}", body, f"/#lista-{w['id']}")
            fields["notified_price"] = price
            result["notified"] = True
        elif price > ref:
            fields["notified_price"] = price  # riparte da qui: avvisa al prossimo calo
    if amz_text:
        if not result["notified"]:
            # Sconto su Amazon senza un nuovo prezzo minimo: notifica a parte, dicendo se altrove costa meno.
            if best and best["total"] < amz["price"] - 0.009:
                amz_text += f". Costa meno su {ebay.persist_shop(best['shop'])}: {_eur(best['total'])}"
            await push.send(w["user_id"], f"Sconto su Amazon: {w['title'][:60]}", amz_text, f"/#lista-{w['id']}")
            result["notified"] = True
        fields["amz_notified"] = amz["price"]
    db.wish_update(w["id"], **fields)
    return result


def _eur(v):
    return f"{v:.2f} €".replace(".", ",")


UPDATE_PUSH = {  # testo della notifica push mandata una volta a ogni nuova versione
    "1.2": ("Cacciaprezzi aggiornata alla versione 1.2",
            "Novità: controllo AI dei risultati, meno offerte sbagliate. Apri l'app per i dettagli."),
    "1.5": ("Cacciaprezzi aggiornata alla versione 1.5",
            "Novità: offerte eBay, importazione della lista Amazon e ricerca più completa. Apri l'app per i dettagli."),
    "1.6": ("Cacciaprezzi aggiornata alla versione 1.6",
            "Novità: link Amazon corti, e quando un prodotto non ha prezzi ora vedi il perché. Apri l'app per i dettagli."),
    "1.7": ("Cacciaprezzi aggiornata alla versione 1.7",
            "Novità: ti avviso quando un prodotto della lista costa meno del solito su Amazon. Apri l'app per i dettagli."),
}


async def announce_version():
    """Una sola notifica per versione a chi ha le notifiche attive. Il server ricorda di averla mandata."""
    if db.meta_get("announced_version") == APP_VERSION:
        return
    title, body = UPDATE_PUSH.get(APP_VERSION, (f"Cacciaprezzi aggiornata alla versione {APP_VERSION}",
                                                 "Apri l'app per scoprire le novità."))
    sent = 0
    for uid in db.sub_users():
        sent += await push.send(uid, title, body, "/")
    # Segnata anche se nessuno l'ha ricevuta: non deve ripartire a ogni riavvio.
    db.meta_set("announced_version", APP_VERSION)
    log.warning("avviso versione %s inviato a %d dispositivi", APP_VERSION, sent)


async def scheduler(app):
    async def loop():
        await asyncio.sleep(30)
        try:
            await announce_version()
        except Exception:
            log.exception("avviso nuova versione")
        await asyncio.sleep(30)
        while True:
            try:
                for wid in db.wish_due(CHECK_HOURS):
                    w = db.wish_get(wid)
                    if w:
                        await check_item(w)
                        await asyncio.sleep(20)  # niente raffiche di richieste
                # Storico passato: cerca con calma la pagina di un solo prodotto per giro,
                # così "Andamento" è pronto quando lo apri e i motori di ricerca non si insospettiscono.
                for wid in db.wish_without_source():
                    w = db.wish_get(wid)
                    if w:
                        await amazon_history_for(w)
                    break
                gc.collect()
            except Exception:
                log.exception("controllo lista desideri")
            await asyncio.sleep(30 * 60)
    task = asyncio.create_task(loop())
    yield
    task.cancel()


# ---------- accesso ----------

PUBLIC_API = {"/api/login", "/api/auth"}


APP_VERSION = "1.7"


async def api_auth(req):
    u = auth.session_user(req.cookies.get(auth.COOKIE))
    return web.json_response({"logged": bool(u), "configured": auth.is_configured(),
                              "username": u["username"] if u else None,
                              "is_admin": bool(u and u["is_admin"]),
                              "version": APP_VERSION,
                              "show_notes": bool(u) and u.get("notes_seen") != APP_VERSION})


async def api_notes_seen(req):
    """Le note di aggiornamento si mostrano una sola volta per utente (su qualsiasi dispositivo)."""
    auth.set_notes_seen(me(req)["id"], APP_VERSION)
    return web.json_response({"ok": True})


async def api_login(req):
    ip = auth.client_ip(req)
    wait = auth.blocked(ip)
    if wait:
        return web.json_response({"error": f"Troppi tentativi. Riprova tra {max(1, wait // 60)} minuti."}, status=429)
    if not auth.is_configured():
        return web.json_response({"error": "Nessun account creato sul server."}, status=503)
    try:
        body = await req.json()
    except Exception:
        body = {}
    name = str(body.get("username") or "").strip()[:64]
    pw = str(body.get("password") or "")[:200]
    user = await asyncio.to_thread(auth.check_login, name, pw)
    if not user:
        auth.record_fail(ip)
        await asyncio.sleep(1)  # rallenta i tentativi automatici
        return web.json_response({"error": "Nome utente o password errati."}, status=401)
    auth.clear_fails(ip)
    token = auth.new_session(user["id"], req.headers.get("User-Agent", ""))
    resp = web.json_response({"ok": True, "username": user["username"], "is_admin": bool(user["is_admin"]),
                              "version": APP_VERSION, "show_notes": user.get("notes_seen") != APP_VERSION})
    resp.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_DAYS * 86400, httponly=True,
                    secure=True, samesite="Strict", path="/")
    return resp


async def api_logout(req):
    auth.end_session(req.cookies.get(auth.COOKIE))
    resp = web.json_response({"ok": True})
    resp.del_cookie(auth.COOKIE, path="/")
    return resp


@web.middleware
async def auth_mw(req, handler):
    if req.path.startswith("/api/") and req.path not in PUBLIC_API:
        user = auth.session_user(req.cookies.get(auth.COOKIE))
        if not user:
            return web.json_response({"error": "Accesso richiesto", "login": True}, status=401)
        if req.method not in ("GET", "HEAD") and req.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return web.json_response({"error": "Richiesta non consentita"}, status=403)
        req["user"] = user
    return await handler(req)


# ---------- file statici ----------

@web.middleware
async def headers_mw(req, handler):
    resp = await handler(req)
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    p = req.path
    if p.startswith("/api/") or p in ("/", "/index.html", "/sw.js"):
        resp.headers["Cache-Control"] = "no-cache"
    else:
        resp.headers["Cache-Control"] = "public, max-age=86400"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


async def index(req):
    return web.FileResponse(STATIC / "index.html")


async def sw(req):
    return web.FileResponse(STATIC / "sw.js", headers={"Service-Worker-Allowed": "/"})


def make_app():
    app = web.Application(middlewares=[headers_mw, auth_mw], client_max_size=64 * 1024)
    app.add_routes([
        web.get("/api/auth", api_auth),
        web.post("/api/login", api_login),
        web.post("/api/logout", api_logout),
        web.post("/api/notes/seen", api_notes_seen),
        web.get("/api/search", api_search),
        web.get("/api/coupons", api_coupons),
        web.get("/api/wishlist", api_wish_list),
        web.post("/api/wishlist", api_wish_add),
        web.patch("/api/wishlist/{id:\\d+}", api_wish_patch),
        web.delete("/api/wishlist/{id:\\d+}", api_wish_delete),
        web.post("/api/wishlist/{id:\\d+}/check", api_wish_check),
        web.get("/api/wishlist/{id:\\d+}/history", api_wish_history),
        web.post("/api/import/parse", api_import_parse),
        web.post("/api/import/add", api_import_add),
        web.get("/api/push/key", api_push_key),
        web.post("/api/push/subscribe", api_push_sub),
        web.post("/api/push/test", api_push_test),
        web.get("/api/health", api_health),
        web.get("/", index),
        web.get("/sw.js", sw),
    ])
    app.router.add_static("/", STATIC, show_index=False)
    app.cleanup_ctx.append(scheduler)
    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    push.public_key()
    web.run_app(make_app(), host=HOST, port=PORT, access_log=None, print=None)
