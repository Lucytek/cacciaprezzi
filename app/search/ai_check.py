"""Controllo delle offerte dubbie con l'AI locale."""
import os

from .. import ai
from .common import clean_shop
from .matching import product_codes, query_key, same_product

AI_SEARCH_TIMEOUT = float(os.environ.get("AI_SEARCH_TIMEOUT", "12"))
AI_BACKGROUND_TIMEOUT = float(os.environ.get("AI_BACKGROUND_TIMEOUT", "90"))


async def ai_filter(q, offers, timeout):
    """L'AI locale controlla solo le offerte dubbie (quelle che le regole tengono senza certezza)
    e scarta quelle che non sono il prodotto cercato. Se l'AI non risponde, restano le regole."""
    info = {"status": "ok", "checked": 0, "removed": []}
    sure = [o["title"] for o in offers if same_product(q, o["title"])]
    # Codici produttore (es. MZ-V9S2T0BW) letti dalle offerte sicure: un titolo che li contiene
    # è lo stesso prodotto anche se non nomina il modello. L'AI questi codici non li conosce.
    codes = {c for t in sure for c in product_codes(t)}
    dubious = list(dict.fromkeys(o["title"] for o in offers
                                 if o["title"] not in sure and not (codes & product_codes(o["title"]))))
    if not dubious:
        return offers, info
    verdicts, status = await ai.verify(q, query_key(q), dubious, timeout, known_codes=sorted(codes)[:6])
    info["status"] = status
    info["checked"] = sum(1 for t in dubious if t in verdicts)
    kept = [o for o in offers if verdicts.get(o["title"]) is not False]
    if not kept:
        # Se l'AI scartasse tutto è più probabile che abbia frainteso la ricerca: teniamo le regole.
        info["status"] = "ignorato"
        return offers, info
    info["removed"] = [{"shop": clean_shop(o["shop"]), "title": o["title"][:120], "total": o["total"]}
                       for o in offers if verdicts.get(o["title"]) is False]
    return kept, info
