"""Ricerca con cache in memoria, condivisa tra utenti e controllo periodico."""
import asyncio
import gc
import time
from collections import OrderedDict

from . import advice, db, ebay, search

CACHE_TTL = 30 * 60
CACHE_MAX = 40

_cache: "OrderedDict[str, tuple[float, dict]]" = OrderedDict()
_locks: dict = {}


def _cache_get(k, max_age=CACHE_TTL):
    v = _cache.get(k)
    if v and time.time() - v[0] < max_age:
        _cache.move_to_end(k)
        return v[1]
    if v and time.time() - v[0] >= CACHE_TTL:
        _cache.pop(k, None)
    return None


def _cache_key(q, url):
    return search.query_key(q) + "|" + (url or "")


def cached(q, url=None, max_age=CACHE_TTL):
    """Il risultato già pronto di una ricerca, se c'è."""
    return _cache_get(_cache_key(q, url), max_age)


def _cache_put(k, val):
    _cache[k] = (time.time(), val)
    while len(_cache) > CACHE_MAX:
        _cache.popitem(last=False)


def cache_size():
    return len(_cache)


def _is_named(q, res):
    """La pagina scelta è davvero il prodotto cercato? Altrimenti il suo prezzo non va nello storico di quel nome."""
    name = (res.get("product") or {}).get("name") or ""
    return search.relevant(q, name) and not search.is_accessory(q, name)


async def do_search(q, force=False, url=None, max_age=CACHE_TTL, check_name=False):
    """Risultati condivisi tra utenti (sono dati di mercato); la cache evita ricerche ripetute.
    check_name: per chi non ha un account, che con nome e pagina diversi potrebbe rovinare lo storico di tutti."""
    key = search.query_key(q)
    ckey = _cache_key(q, url)
    if not force:
        hit = _cache_get(ckey, max_age)
        if hit:
            return {**hit, "cached": True}
    lock = _locks.setdefault(ckey, asyncio.Lock())
    async with lock:
        if not force:
            hit = _cache_get(ckey, max_age)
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
            if cheapest and (not check_name or not url or _is_named(q, res)):
                db.record_price(key, cheapest["total"], ebay.persist_shop(cheapest["shop"]), res["shops_count"])
            res["history"] = db.history(key)
            res["advice"] = advice.advise(res["history"][:-1] if res["history"] else [],
                                          cheapest["total"] if cheapest else None)
        res["url"] = url
        _cache_put(ckey, res)
        _locks.pop(ckey, None)
        gc.collect()
        return res
