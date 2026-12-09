"""Importazione della lista desideri Amazon: dal link di una lista pubblica oppure da righe incollate
(link Amazon o nomi dei prodotti). Ogni prodotto viene abbinato al modello giusto su Idealo."""
import asyncio
import re
import urllib.parse

from selectolax.lexbor import LexborHTMLParser as HTML

from . import search as S

MAX_ITEMS = 30
AMAZON_HOSTS = re.compile(r"(^|\.)amazon\.(it|com|de|fr|es|co\.uk|nl)$")
SHORT_HOSTS = {"amzn.eu", "amzn.to", "a.co"}


class ImportError_(Exception):
    """Errore con messaggio da mostrare all'utente."""


def _host(u):
    return urllib.parse.urlparse(u).netloc.lower().split(":")[0]


def is_amazon(u):
    h = _host(u)
    return bool(AMAZON_HOSTS.search(h)) or h in SHORT_HOSTS


def short_name(title):
    """I titoli Amazon sono lunghissimi: si tiene la parte iniziale, quella con marca e modello."""
    t = S.clean_text(title)
    t = re.split(r"\s[-–|]\s|,|\(|\[", t)[0]
    words = t.split()
    return " ".join(words[:9])


def name_from_amazon_url(u):
    """Il nome dalla parte descrittiva del link: amazon.it/Crucial-P310-2TB-.../dp/B0... -> 'Crucial P310 2TB ...'."""
    path = urllib.parse.urlparse(u).path
    m = re.match(r"/([^/]+)/(?:dp|gp/product)/[A-Z0-9]{10}", path)
    if not m:
        return None
    slug = urllib.parse.unquote(m.group(1))
    return short_name(slug.replace("-", " "))


# ---------- lista pubblica ----------

def parse_wishlist(html):
    doc = HTML(html)
    items = []
    for a in doc.css('a[id^="itemName_"]'):
        title = S.clean_text(a.attributes.get("title") or a.text())
        if title:
            items.append(title)
    return list(dict.fromkeys(items))


async def read_wishlist(url):
    if not is_amazon(url) or not re.search(r"/(hz/wishlist/ls|gp/registry/wishlist|hz/wishlist/genericItemsPage)/", url):
        raise ImportError_("Questo non sembra il link di una lista desideri Amazon.")
    async with S.new_session() as s:
        try:
            r = await s.get(url, timeout=S.TIMEOUT, headers=S.HEADERS)
        except Exception:
            raise ImportError_("Amazon non risponde in questo momento. Riprova o usa «Incolla prodotti».")
    html = r.text or ""
    items = parse_wishlist(html) if r.status_code == 200 else []
    if items:
        return items[:MAX_ITEMS]
    if r.status_code == 503 or "validateCaptcha" in html or "api-services-support@amazon.com" in html:
        raise ImportError_("Amazon non permette di leggere la lista dal server. Usa «Incolla prodotti».")
    raise ImportError_("Non ho trovato prodotti: la lista è vuota, privata o il link non è corretto. "
                       "Rendila pubblica o condivisa, oppure usa «Incolla prodotti».")


# ---------- righe incollate ----------

async def resolve_line(session, line):
    """Una riga incollata -> nome del prodotto (o None se è un link Amazon senza nome leggibile)."""
    line = line.strip()
    if not line.lower().startswith("http"):
        # Un titolo Amazon incollato per intero è troppo lungo per cercarlo: si tiene marca e modello.
        return short_name(line) if len(line.split()) > 9 or "," in line else line[:120]
    if not is_amazon(line):
        return None
    if _host(line) in SHORT_HOSTS:
        # Link corto: si legge solo l'indirizzo di arrivo, senza aprire la pagina del prodotto.
        try:
            r = await session.get(line, timeout=S.TIMEOUT, allow_redirects=False)
            line = r.headers.get("location") or line
        except Exception:
            return None
    return name_from_amazon_url(line)


# ---------- abbinamento con Idealo ----------

def _attempts(name):
    """Prima il nome intero, poi sempre più corto (marca e modello): i titoli Amazon contengono
    parole tecniche (Gen4, NVMe, Wireless…) che su Idealo non compaiono nel nome."""
    words = name.split()
    out = [name] + [" ".join(words[:k]) for k in (5, 4, 3, 2) if k < len(words)]
    return [a for a in dict.fromkeys(out) if len(a) >= 3]


async def match(name, sem):
    """Cerca il prodotto su Idealo e sceglie il modello più vicino."""
    async with sem:
        async with S.new_session() as session:
            for i, q in enumerate(_attempts(name)):
                found = await S.idealo_search(session, q)
                best = next((o for o in found if S.same_product(q, o["name"])), None) \
                    or next((o for o in found if S.relevant(q, o["name"]) and not S.is_accessory(q, o["name"])), None)
                if best:
                    return {"input": name, "name": best["name"], "found": True, "price_from": best["price_from"],
                            "url": best["url"], "image": best["image"], "offers": best.get("offers"),
                            # Trovato solo con un nome accorciato: potrebbe essere un'altra capacità o variante.
                            "approx": i > 0}
    return {"input": name, "name": name, "found": False, "price_from": None, "url": None, "image": None}


async def parse(mode, value):
    value = (value or "").strip()
    if not value:
        raise ImportError_("Incolla il link della lista o almeno un prodotto.")
    unknown = []
    if mode == "link":
        names = [short_name(t) for t in await read_wishlist(value.split()[0])]
    else:
        lines = [l for l in value.splitlines() if l.strip()][:MAX_ITEMS]
        async with S.new_session() as session:
            resolved = await asyncio.gather(*(resolve_line(session, l) for l in lines))
        names = []
        for line, n in zip(lines, resolved):
            if n:
                names.append(n)
            else:
                unknown.append(line.strip()[:80])
    names = list(dict.fromkeys(n for n in names if len(n) >= 3))
    if not names:
        raise ImportError_("Non ho riconosciuto nessun prodotto. Prova a incollare i nomi, uno per riga.")
    sem = asyncio.Semaphore(3)  # poche ricerche insieme: Idealo non va sommerso
    items = await asyncio.gather(*(match(n, sem) for n in names))
    return {"items": items, "unknown": unknown}
