"""Controllo dei prezzi dei prodotti in lista desideri e notifiche di ribasso."""
import asyncio
import json
import logging
import time

from . import db, ebay, importer, push, search
from .cached_search import do_search

DROP_MIN = 0.01  # notifica se il prezzo scende almeno dell'1%
AMZ_TTL = 6 * 3600
AMZ_RETRY_DAYS = 7  # se il prodotto non è su tracciaprezzo.it, si riprova a cercarlo dopo una settimana

log = logging.getLogger("prezzi")
_amz_cache: dict = {}
AMZ_CACHE_MAX = 300

SOLD_OUT = {"code": "esaurito", "title": "Nessuna offerta disponibile ora",
            "text": "I negozi che lo vendevano non lo hanno disponibile in questo momento.",
            "abroad": [], "elsewhere": [], "partial": False}


async def _find_pages(w):
    """Prima ricerca completa di un prodotto importato senza pagine note. Restituisce il motivo se non ha offerte."""
    # Nome accorciato, se è un titolo lunghissimo copiato da Amazon.
    q = importer.short_name(w["query"]) if len(w["query"].split()) > 9 or "," in w["query"] else w["query"]
    res = await do_search(q)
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
    return res.get("why")


def _drop_text(diff, price, shop, hit_target, amz_text):
    body = f"Ora {price:.2f} € su {shop}"
    if diff > 0:
        body += f" (−{diff:.2f} €)"
    if hit_target:
        body += " · obiettivo raggiunto"
    if amz_text:
        body += f" · {amz_text}"
    return body


def _eur(v):
    return f"{v:.2f} €".replace(".", ",")


async def check_item(w):
    why = await _find_pages(w) if not w["urls"] else None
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
        why = SOLD_OUT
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
            body = _drop_text(ref - price, price, shop, hit_target, amz_text)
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


async def check_new(ids):
    for wid in ids:
        try:
            w = db.wish_get(wid)
            if w and not w["checked"]:
                await check_item(w)
        except Exception:
            log.exception("primo controllo prodotto aggiunto")
        await asyncio.sleep(5)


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
    if len(_amz_cache) >= AMZ_CACHE_MAX:
        _amz_cache.clear()
    _amz_cache[w["key"]] = (time.time(), res)
    return res
