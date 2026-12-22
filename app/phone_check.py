"""Prezzo di adesso di un prodotto seguito nell'app iPhone. Lista e storico stanno sul telefono: qui non si salva nulla."""
import time
from collections import OrderedDict

from . import db, ebay, importer, search, signed_urls
from .cached_search import do_search
from .search.ai_check import AI_SEARCH_TIMEOUT
from .wish_check import SOLD_OUT

CACHE_TTL = 30 * 60
CACHE_MAX = 300
_cache: "OrderedDict[tuple, tuple[float, dict]]" = OrderedDict()


def cached(q, urls):
    hit = _cache.get((q.lower(), *urls))
    return hit[1] if hit and time.time() - hit[0] < CACHE_TTL else None


async def _read(q, urls):
    """(offerta migliore, motivo se manca, nome usato, pagine)."""
    if urls:
        best, _, _ = await search.recheck(urls, q, ai_timeout=AI_SEARCH_TIMEOUT)
        return best, None if best else SOLD_OUT, q, urls
    name = importer.short_name(q) if len(q.split()) > 9 or "," in q else q
    res = await do_search(name, check_name=True)
    best = search.cheapest_reliable(res["offers"])
    return best, None if best else res.get("why"), res.get("fallback") or q, res["sources"]


async def check(q, urls):
    best, why, name, pages = await _read(q, urls)
    out = {"price": best["total"] if best else None, "shop": ebay.persist_shop(best["shop"]) if best else None,
           "url": best["url"] if best else None, "why": why, "query": name,
           "sources": signed_urls.sign(list(dict.fromkeys(pages))), "amazon": db.amazon_info(search.query_key(q))}
    _cache[(q.lower(), *urls)] = (time.time(), out)
    while len(_cache) > CACHE_MAX:
        _cache.popitem(last=False)
    return out
