"""Codice a barre (EAN/UPC) scritto a mano o letto con la fotocamera dell'iPhone: da qui si ricava il nome
del prodotto, perché i comparatori trovano poco cercando solo il numero."""
import collections
import re

from . import importer
from .search import public_web, web
from .search.common import domain

# Open Food Facts: banca dati libera dei prodotti alimentari, con API pubblica fatta per questo uso.
OFF_URL = "https://world.openfoodfacts.org/api/v2/product/{}?fields=product_name_it,product_name,brands,quantity"
OFF_HEADERS = {"User-Agent": "Cacciaprezzi/2.0 (confronto prezzi personale)"}
_names: dict = {}


def is_barcode(text):
    """Solo cifre, lunghezza di un EAN-8, UPC-A, EAN-13 o GTIN-14, con la cifra di controllo giusta."""
    s = (text or "").strip()
    if not re.fullmatch(r"\d{8}|\d{12,14}", s):
        return False
    digits = [int(c) for c in s[:-1]][::-1]
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(digits))
    return (10 - total % 10) % 10 == int(s[-1])


async def _from_open_food_facts(session, code):
    try:
        r = await public_web.get(session, OFF_URL.format(code), headers=OFF_HEADERS, timeout=8)
        p = (r.json() or {}).get("product") if r.status_code == 200 else None
    except Exception:
        return None
    if not p:
        return None
    name = (p.get("product_name_it") or p.get("product_name") or "").strip()
    brand = (p.get("brands") or "").split(",")[0].strip()
    if not name:
        return None
    if brand and len(brand.split()) <= 2 and brand.lower() not in name.lower():  # niente ragioni sociali lunghe
        name = f"{brand} {name}"
    qty = re.sub(r"\s*(℮|\be)$", "", (p.get("quantity") or "").strip())  # il simbolo ℮ delle confezioni
    return f"{name} {qty}".strip() if qty and qty.lower() not in name.lower() else name


async def _from_web(session, code):
    """Il nome che ricorre di più nei titoli delle pagine che riportano il codice."""
    results, _ = await web.web_search_ex(session, code)
    names = []
    for r in results[:10]:
        host = domain(r.get("url", ""))
        # Solo pagine che riportano davvero il codice: per un codice sconosciuto i motori danno risultati a caso.
        seen = " ".join((r.get("title", ""), r.get("snippet", ""), r.get("url", "")))
        if code not in seen or any(x in host for x in web.NOT_SHOPS):
            continue
        name = importer.short_name(re.sub(r"\b" + code + r"\b", " ", r.get("title", "")))
        name = re.split(r"\s[|–—-]\s", name)[0].strip(" -|·:")
        if len(name) >= 6:
            names.append(name)
    if not names:
        return None
    counts = collections.Counter(n.lower() for n in names)
    best = counts.most_common(1)[0][0]
    return next(n for n in names if n.lower() == best)


def is_known(code):
    return code in _names


async def name_from_barcode(code):
    """Nome del prodotto dal codice a barre, oppure None. I risultati restano in memoria."""
    if code in _names:
        return _names[code]
    if len(_names) > 500:
        _names.clear()
    async with web.new_session() as s:
        name = await _from_open_food_facts(s, code) or await _from_web(s, code)
    _names[code] = name
    return name
