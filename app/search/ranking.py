"""Classifica delle offerte: doppioni, prezzi sospetti e punteggio."""
from .common import clean_shop
from .matching import is_used


def dedupe(offers, want_used=False):
    """Un'offerta per negozio (la più economica), niente usato se non richiesto, niente prezzi fuori scala."""
    by_shop = {}
    for o in offers:
        o["shop"] = clean_shop(o["shop"])
        o["used"] = is_used(o["title"]) or is_used(o["url"])
        if o["used"] and not want_used:
            continue
        k = o["shop"].lower().replace("www.", "")
        if k not in by_shop or o["total"] < by_shop[k]["total"]:
            by_shop[k] = o
    out = sorted(by_shop.values(), key=lambda x: x["total"])
    if len(out) >= 3:
        med = out[len(out) // 2]["total"]
        kept = []
        for o in out:
            if o["total"] > med * 2.0:
                continue  # quasi sempre un prodotto diverso (kit più grande, bundle)
            if o["total"] < med * 0.45:
                # Su Idealo il prodotto è quello giusto: lo teniamo ma avvisiamo. Altrove è spesso un accessorio.
                if o.get("via") != "Idealo":
                    continue
                o["suspicious"] = True
            kept.append(o)
        out = kept
    return out


def score_offers(offers):
    if not offers:
        return offers
    best = min(o["total"] for o in offers)
    for o in offers:
        p = best / o["total"] * 100
        if o["shop_rating"] is not None:
            conf = min((o["shop_ratings"] or 0) / 30, 1)
            r = (o["shop_rating"] / 5 * 100) * conf + 70 * (1 - conf)
        else:
            r = 60
        reg = {"IT": 100, "UE": 85, "?": 70, "extra-UE": 40}.get(o["region"], 70)
        ship = 100 if o["shipping_known"] else 80
        o["score"] = round(0.66 * p + 0.18 * r + 0.10 * reg + 0.06 * ship)
        notes = []
        if o["region"] == "extra-UE":
            notes.append("Venditore extra UE: possibili dogana e IVA all'arrivo")
        elif o["region"] == "UE":
            notes.append("Negozio UE: verifica spedizione e resi verso l'Italia")
        if not o["shipping_known"]:
            notes.append("Spedizione non indicata")
        if o.get("aggregate"):
            notes.append("Prezzo minimo segnalato da un sito di confronto")
        if o.get("suspicious"):
            notes.append("Prezzo molto più basso degli altri: verifica venditore e recensioni prima di comprare")
        o["notes"] = notes
    # Le offerte sospette vanno in fondo a "Migliore" (restano prime in "Più economico", con l'avviso).
    normal = [o["score"] for o in offers if not o.get("suspicious")]
    if normal:
        # Ricalcola il punteggio prezzo delle normali rispetto alla migliore normale, così non sono penalizzate.
        best_n = min(o["total"] for o in offers if not o.get("suspicious"))
        for o in offers:
            if not o.get("suspicious"):
                o["score"] = round(o["score"] + 0.66 * (best_n / o["total"] * 100 - best / o["total"] * 100))
        floor = min(o["score"] for o in offers if not o.get("suspicious"))
        for o in offers:
            if o.get("suspicious"):
                o["score"] = max(0, min(o["score"], floor - 1))
    return offers


def cheapest_reliable(offers):
    """Prezzo più basso escludendo le offerte sospette (se ce ne sono di normali)."""
    pool = [o for o in offers if not o.get("suspicious")] or offers
    return min(pool, key=lambda o: o["total"]) if pool else None


def amazon_offer(offers):
    """L'offerta venduta da Amazon.it letta da Idealo. Esclusi i venditori esterni (amazon-marketplace.it),
    che cambiano di continuo, e i prezzi Amazon riportati da altri siti, che possono essere vecchi."""
    return next((o for o in offers if o["shop"].lower() == "amazon.it" and o.get("via") == "Idealo"
                 and not o.get("suspicious")), None)
