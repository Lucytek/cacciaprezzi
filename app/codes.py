"""Codici sconto: si salvano nel database e si rileggono al massimo una volta al giorno per negozio e fonte.

I siti di codici bloccano chi legge molte pagine di fila: i negozi pronti si aggiornano in sottofondo,
uno per volta e con calma, così i numeri sono già lì quando si apre la sezione Codici.
"""
import asyncio
import logging
import random
import re

from . import db, search
from .confirmed_codes import NAMES, choose

# Negozi già pronti da toccare nella sezione Codici.
GROUPS = {
    "Moda e sport": ["Zalando", "Nike", "Adidas", "SHEIN", "ASOS", "H&M", "Bershka", "Decathlon", "YOOX", "Zara", "Foot Locker"],
    "Elettronica": ["Amazon", "MediaWorld", "eBay", "Unieuro", "Samsung", "Lenovo", "HP", "Dell", "Apple", "ePrice",
                    "Back Market", "Refurbed", "BPM-Power", "Comet"],
    "Casa e tempo libero": ["IKEA", "Leroy Merlin", "LEGO", "Dyson", "IBS", "Temu", "AliExpress"],
    "Bellezza": ["Notino", "Sephora", "KIKO", "Yves Rocher"],
    "Cibo e viaggi": ["Just Eat", "Glovo", "Booking", "Expedia", "Trenitalia", "Italo", "FlixBus", "Lastminute"],
}
FRESH = 24 * 3600
MAX_CODES = 20
VISIT_DAYS = 7          # senza visite alla sezione l'aggiornamento automatico si ferma
RETRY = 3600            # un negozio che non si riesce a leggere si ritenta dopo un'ora
# hotdeals.com è il più severo con chi legge tanto: si aggiorna a parte, molto più lentamente.
QUICK, SLOW = ("topnegozi", "picodi"), ("hotdeals",)
QUICK_PAUSE = (60, 90)  # secondi tra un negozio e l'altro

_locks: dict = {}
_tried: dict = {}       # (negozio, fonti) -> ultimo tentativo automatico
log = logging.getLogger("prezzi")


def _key(name):
    """'Foot Locker', 'foot-locker' e 'footlocker' sono lo stesso negozio."""
    return re.sub(r"[^a-z0-9]", "", search.site_name(name))


_READY = {_key(name): name for names in GROUPS.values() for name in names}


def _saved(key):
    """Ultima lettura di ogni fonte per questo negozio: {fonte: {"ts", "data"}}."""
    rows = {source: db.codes_get(f"{source}:{key}") for source in search.SOURCES}
    return {source: row for source, row in rows.items() if row}


def _answer(name, saved):
    """Risposta per l'app. La scelta si rifà a ogni richiesta: col passare dei giorni un codice smette di essere confermato."""
    data = {source: row["data"] for source, row in saved.items()}
    hot = data.get("hotdeals", {})
    codes, discarded = choose(hot.get("codes", []), *(data.get(s, {}).get("codes", []) for s in ("topnegozi", "picodi")))
    fresh = [s for s in saved if db.now() - saved[s]["ts"] < FRESH]
    return {"shop": name, "site": hot.get("site"), "similar": hot.get("similar", []), "codes": codes[:MAX_CODES],
            "discarded": discarded, "status": "ok" if codes else "nessuno" if fresh else "non_disponibile",
            "missing": [NAMES[s] for s in search.SOURCES if s not in fresh], "search_url": search.web_search_url(name)}


async def _refresh(key, name, sources):
    """Rilegge insieme le fonti con dati più vecchi di un giorno. Se una non risponde restano i suoi dati precedenti."""
    async with _locks.setdefault(key, asyncio.Lock()):
        saved = _saved(key)
        old = [s for s in sources if s not in saved or db.now() - saved[s]["ts"] >= FRESH]
        for source, data in zip(old, await asyncio.gather(*(search.read_source(s, name) for s in old))):
            if data:
                db.codes_set(f"{source}:{key}", data)
    _locks.pop(key, None)


def _is_fresh(key):
    saved = _saved(key)
    return all(s in saved and db.now() - saved[s]["ts"] < FRESH for s in search.SOURCES)


async def shop_codes(text, may_read=lambda: True):
    """Codici confermati di un negozio: 'ok', 'nessuno' (niente di confermato) o 'non_disponibile'
    (nessuna fonte risponde e non c'è nulla di salvato). None se il testo non contiene un nome utilizzabile.
    may_read: chiesto prima di leggere le fonti; se risponde falso restano i codici già salvati."""
    name, key = search.site_name(text), _key(text)
    if not key:
        return None
    if not _is_fresh(key) and may_read():
        await _refresh(key, _READY.get(key, name), search.SOURCES)
    return _answer(name, _saved(key))


async def coupons(shops, may_read=lambda: True):
    """Codici confermati per i negozi dei risultati di ricerca (al massimo 3 negozi, 5 codici ciascuno)."""
    shops = list(dict.fromkeys(search.clean_shop(s) for s in shops if s))[:3]
    found = await asyncio.gather(*(shop_codes(s, may_read) for s in shops))
    return [{**r, "shop": shop, "codes": r["codes"][:5]} for shop, r in zip(shops, found) if r]


def ready_shops():
    """Negozi pronti, con quanti codici confermati hanno. Quelli controllati e senza codici non compaiono;
    quelli ancora da controllare hanno codes = None."""
    db.meta_set("codes_visit", str(db.now()))
    groups = []
    for title, names in GROUPS.items():
        shops = []
        for name in names:
            saved = _saved(_key(name))
            count = len(_answer(name, saved)["codes"]) if saved else None
            # Senza codici si nasconde solo se hanno risposto tutte le fonti: una in pausa potrebbe averne.
            if count == 0 and len(saved) < len(search.SOURCES):
                count = None
            if count != 0:
                shops.append({"name": name, "codes": count})
        if shops:
            # Prima chi ha codici di sicuro, poi chi è ancora da controllare.
            groups.append({"title": title, "shops": sorted(shops, key=lambda s: s["codes"] is None)})
    return {"groups": groups}


def _next_shop(sources):
    """Il negozio pronto controllato da più tempo, se i suoi dati hanno più di un giorno."""
    def last_read(key):
        saved = _saved(key)
        return min(saved[s]["ts"] if s in saved else 0 for s in sources)

    waiting = [k for k in _READY if db.now() - last_read(k) >= FRESH and db.now() - _tried.get((k, sources), 0) >= RETRY]
    return min(waiting, key=last_read, default=None)


async def refresh_one(sources):
    """Aggiorna un solo negozio pronto. Falso se non c'è nulla da fare."""
    visit = db.meta_get("codes_visit")  # assente = sezione nuova: si preparano comunque i numeri
    if visit and db.now() - int(visit) > VISIT_DAYS * 86400:
        return False
    active = tuple(s for s in sources if not search.source_paused(s))
    key = _next_shop(active) if active else None
    if not key:
        return False
    _tried[(key, active)] = db.now()
    await _refresh(key, _READY[key], active)
    return True


async def keep_ready():
    """Tiene pronti i numeri dei negozi: al primo avvio li riempie in circa un'ora, poi li rinnova ogni giorno."""
    while True:
        try:
            busy = await refresh_one(QUICK)
        except Exception:
            log.exception("aggiornamento codici sconto")
            busy = False
        await asyncio.sleep(random.uniform(*QUICK_PAUSE) if busy else 30 * 60)
