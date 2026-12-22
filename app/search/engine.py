"""Il flusso completo di una ricerca, dalla scoperta delle pagine al risultato finale."""
import asyncio
import time

from .. import ebay
from .ai_check import AI_BACKGROUND_TIMEOUT, AI_SEARCH_TIMEOUT, ai_filter
from .common import clean_text
from .explain import explain_empty
from .matching import extra_words, is_accessory, is_used, keep_offer, mentions, page_hint, query_key, relevant
from .ranking import amazon_offer, cheapest_reliable, dedupe, score_offers
from .shops import idealo_search, is_idealo_product, read_category, read_page
from .web import MAX_PAGES, discover, new_session

MAX_OPTIONS = 16        # modelli proposti al massimo


def build_options(q, lists, exclude=()):
    """Modelli da proporre (ordine di popolarità di Idealo), filtrati per pertinenza."""
    want_used = is_used(q)
    seen, out = set(exclude), []
    for lst in lists:
        for o in lst:
            text = o["name"] + " " + o["desc"]
            if o["url"] in seen or not relevant(q, text) or is_accessory(q, o["name"]):
                continue
            if is_used(o["name"]) and not want_used:
                continue
            seen.add(o["url"])
            out.append(o)
    return out[:MAX_OPTIONS]


def filter_ebay(q, ebay_offers, want_used):
    """Le offerte eBay passano dagli stessi filtri degli altri negozi (pertinenza, accessori, usato)."""
    kept = []
    for o in ebay_offers:
        o["title"] = clean_text(o["title"])
        if (is_used(o["title"]) or is_used(o.get("condition"))) and not want_used:
            continue
        if keep_offer(q, o["title"], o["title"]):
            kept.append(o)
    return kept


def _pick_models(q, found, want_used):
    """Indirizzi dei tre modelli Idealo più vicini alla ricerca."""
    good = [o for o in found
            if relevant(q, o["name"]) and not is_accessory(q, o["name"])
            and (want_used or not is_used(o["name"]))]
    # Prima i modelli più vicini a quanto cercato (meno parole in più), poi l'ordine di Idealo.
    good.sort(key=lambda o: extra_words(q, o["name"]))
    return [o["url"] for o in good][:3]


def _select_offers(q, url, pages, web_titles, want_used):
    """Tiene solo le offerte del prodotto cercato. Restituisce prodotti, offerte e conteggio degli scarti."""
    products, offers = [], []
    dropped = {"used": 0, "accessory": 0}  # offerte scartate: servono a spiegare un risultato vuoto
    for page, offs in pages:
        if not page:
            continue
        for o in offs:
            if mentions(q, o.get("title") or ""):
                if is_used(o["title"]) and not want_used:
                    dropped["used"] += 1
                elif is_accessory(q, o["title"]):
                    dropped["accessory"] += 1
        page["name"] = clean_text(page["name"])
        chosen = url is not None and page["url"] == url
        if not chosen and ((is_used(page["name"]) and not want_used) or is_accessory(q, page["name"])):
            continue
        hint = page_hint(q, page["name"], page["url"], web_titles.get(page["url"], ""))
        if hint:
            page["name"] = f"{page['name']} · {hint}"
        for o in offs:
            o["title"] = clean_text(o["title"])
            if hint and not relevant(q, o["title"]):
                o["title"] = f"{o['title']} · {hint}"
        kept = [o for o in offs if (chosen and not is_accessory(q, o["title"])) or keep_offer(q, page["name"], o["title"])]
        if not kept:
            continue
        if relevant(q, page["name"]):
            products.append(page)
        elif page["source"] == "idealo" or not products:
            products.append({**page, "name": kept[0]["title"]} if page["source"] != "idealo" else page)
        offers.extend(kept)
    return products, offers, dropped


async def search(q, url=None):
    """url: pagina Idealo di un modello scelto tra le opzioni (facoltativa)."""
    t0 = time.time()
    url = url if is_idealo_product(url) else None
    want_used = is_used(q)
    async with new_session() as session:
        web_titles, web_info = {}, {}
        found, (web_urls, cats), (ebay_offers, ebay_abroad) = await asyncio.gather(
            idealo_search(session, q), discover(session, q, web_titles, web_info), ebay.search_ex(q, want_used))
        # Modelli Idealo il cui nome corrisponde alla ricerca: le loro pagine danno le offerte dei negozi.
        if url:
            picks = [url]
        else:
            picks = _pick_models(q, found, want_used)
        urls = list(dict.fromkeys(picks + web_urls))[:MAX_PAGES]
        results = await asyncio.gather(*(read_page(session, u) for u in urls),
                                       *(read_category(session, c) for c in cats))
    pages, cat_lists = results[:len(urls)], [found] + list(results[len(urls):])
    products, offers, dropped = _select_offers(q, url, pages, web_titles, want_used)
    ebay_kept = filter_ebay(q, ebay_offers, want_used)
    if ebay_kept and not products:
        e = ebay_kept[0]
        products.append({"name": e["title"], "image": e.get("image"), "rating": None, "rating_count": None,
                         "url": e["url"], "source": "ebay"})
    offers.extend(ebay_kept)
    options = build_options(q, cat_lists, exclude=[p["url"] for p in products])
    # Ricerca generica (es. "ssd 2tb"): le offerte sono di prodotti diversi, meglio far scegliere un modello.
    generic = url is None and len(options) >= 3 and (not picks or len({p["name"].lower() for p in products}) != 1)
    for o in ebay_offers:
        if o not in ebay_kept and mentions(q, o["title"]):
            if (is_used(o["title"]) or is_used(o.get("condition"))) and not want_used:
                dropped["used"] += 1
            elif is_accessory(q, o["title"]):
                dropped["accessory"] += 1
    ai_info = None
    before_ai = len(offers)
    if not generic and offers:
        # Prima di togliere i doppioni: un'offerta sbagliata più economica non deve nascondere quella giusta.
        offers, ai_info = await ai_filter(q, offers, AI_SEARCH_TIMEOUT)
    offers = score_offers(dedupe(offers, want_used))
    why = None
    if not offers:
        why = explain_empty(q, want_used, ebay_abroad, web_info, dropped, before_ai, options)
    offers.sort(key=lambda o: -o["score"])
    main = max(products, key=lambda p: (p["url"] == url, p["source"] == "idealo", -extra_words(q, p["name"]),
                                        p.get("rating_count") or 0), default=None)
    shops = sorted({o["shop"] for o in offers})
    return {
        "query": q, "key": query_key(q), "product": main, "offers": offers,
        "options": options, "generic": generic, "ai": ai_info, "why": why,
        # Le pagine eBay non servono ai ricontrolli: eBay si interroga di nuovo tramite le API.
        "sources": [p["url"] for p in products if p["source"] != "ebay"], "shops_count": len(shops),
        "pages_read": len(urls) + len(cats) + 1, "seconds": round(time.time() - t0, 1),
    }


async def recheck(urls, q, ai_timeout=AI_BACKGROUND_TIMEOUT):
    """Ricontrollo leggero per la lista desideri: rilegge le pagine già note e interroga eBay.
    Restituisce (offerta migliore, offerta venduta da Amazon.it o None, pagine Idealo lette davvero)."""
    want_used = is_used(q)
    async with new_session() as session:
        pages, ebay_offers = await asyncio.gather(
            asyncio.gather(*(read_page(session, u) for u in urls[:MAX_PAGES])),
            ebay.search(q, want_used, timeout=30))
    offers = filter_ebay(q, ebay_offers, want_used)
    for page, offs in pages:
        if page and (want_used or not is_used(page["name"])) and not is_accessory(q, page["name"]):
            for o in offs:
                o["title"] = clean_text(o["title"])
            offers.extend(o for o in offs if keep_offer(q, clean_text(page["name"]), o["title"]))
    if offers:
        # In background il tempo non conta: l'AI ha più margine. Evita notifiche per offerte sbagliate.
        offers, _ = await ai_filter(q, offers, ai_timeout)
    offers = score_offers(dedupe(offers, want_used))
    idealo_read = any(page and page.get("source") == "idealo" for page, _ in pages)
    return cheapest_reliable(offers), amazon_offer(offers), idealo_read
