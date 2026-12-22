"""Lettura dei codici sconto di un negozio dalle fonti, una pagina per fonte."""
import difflib
import re
import time
import urllib.parse
from collections import Counter

from . import public_web
from .common import HEADERS, TIMEOUT
from .discounts import HOTDEALS, parse_hotdeals
from .editorial_codes import PICODI, TOPNEGOZI, parse_picodi, parse_topnegozi
from .web import new_session

SOURCES = ("hotdeals", "topnegozi", "picodi")
MAX_CODES = 40
INDEX_TTL = 7 * 86400     # l'elenco dei negozi cambia di rado
SOURCE_PAUSE = 6 * 3600   # se un sito chiede una verifica anti-bot non la si aggira: si lascia stare a lungo

_letters: dict = {}       # iniziale -> (quando, negozi)
_paused: dict = {}        # fonte -> fino a quando


def site_name(text):
    """'https://www.zalando.it/uomo' -> 'zalando', 'it.shein.com' -> 'shein', 'mediaworld.it (MKP)' -> 'mediaworld'."""
    s = re.sub(r"\(.*?\)", "", text or "").strip().lower()
    s = re.sub(r"^https?://", "", s)
    if re.match(r"^[^\s/]+\.[a-z]{2,}(?:[/?#:]|$)", s):
        parts = [p for p in re.split(r"[/?#:]", s)[0].split(".")[:-1] if p]
        if len(parts) > 1 and parts[-1] in ("co", "com"):
            parts.pop()  # amazon.co.uk
        s = parts[-1] if parts else ""
    s = re.sub(r"\s+(it|italia|italy)$", "", s)
    return re.sub(r"\s+", " ", s).strip()


def slugs_for(name):
    """Come il nome può essere scritto nell'indirizzo della pagina: 'leroy merlin' -> leroy-merlin, leroymerlin."""
    words = re.findall(r"[a-z0-9-]+", name.lower().replace("&", "").replace("'", "").replace(".", ""))
    return list(dict.fromkeys(s for s in ("-".join(words).strip("-"), "".join(words).strip("-")) if s))


def source_paused(source):
    """True mentre la fonte è in pausa dopo un blocco."""
    return time.time() < _paused.get(source, 0)


async def _get(session, source, url):
    """(codice di risposta, pagina). Codice 0 se il sito non risponde o ci ha fermati."""
    if source_paused(source):
        return 0, ""
    try:
        r = await public_web.get(session, url, timeout=TIMEOUT, headers=HEADERS)
    except Exception:
        return 0, ""
    if "/verify" in str(r.url) or r.status_code in (403, 429):
        _paused[source] = time.time() + SOURCE_PAUSE
        return 0, ""
    if r.status_code == 200 and not str(r.url).split("?")[0].rstrip("/").endswith(url.rsplit("/", 1)[1]):
        return 404, ""  # negozio sconosciuto: il sito ha portato a un'altra pagina
    return r.status_code, r.text or ""


# ---------- hotdeals.com ----------

async def _shops_by_letter(session, letter):
    """Negozi presenti su hotdeals.com con questa iniziale."""
    when, shops = _letters.get(letter, (0, []))
    if time.time() - when > INDEX_TTL:
        status, html = await _get(session, "hotdeals", f"{HOTDEALS}/negozi/{letter}")
        shops = sorted(set(re.findall(r"/negozi/codice-sconto-([a-z0-9-]+)", html))) if status == 200 else []
        if shops:
            _letters[letter] = (time.time(), shops)
    return shops


def _hotdeals_page(slug, html):
    sites = Counter(re.findall(r'data-merchant="([a-z0-9.-]+)"', html))
    return {"codes": parse_hotdeals(html, slug)[:MAX_CODES], "similar": [],
            "site": sites.most_common(1)[0][0] if sites else None}


async def _read_hotdeals(session, name):
    slugs = slugs_for(name)
    for slug in slugs:
        status, html = await _get(session, "hotdeals", f"{HOTDEALS}/negozi/codice-sconto-{slug}")
        if status == 200:
            return _hotdeals_page(slug, html)
        if status != 404:
            return None
    # Il sito può usare i trattini in modo diverso (footlocker -> foot-locker): lo si cerca nell'elenco.
    shops = await _shops_by_letter(session, slugs[0][0])
    if not shops:
        return None
    plain = {s.replace("-", ""): s for s in shops}
    compact = slugs[-1].replace("-", "")
    if compact in plain and plain[compact] not in slugs:
        status, html = await _get(session, "hotdeals", f"{HOTDEALS}/negozi/codice-sconto-{plain[compact]}")
        return _hotdeals_page(plain[compact], html) if status == 200 else None
    close = difflib.get_close_matches(compact, plain, n=3, cutoff=0.75)
    return {"codes": [], "similar": [plain[c].replace("-", " ") for c in close if c != compact], "site": None}


# ---------- Topnegozi e Picodi ----------

async def _read_editorial(session, source, name):
    base, parse = {"topnegozi": (TOPNEGOZI + "/", parse_topnegozi), "picodi": (PICODI + "/it/", parse_picodi)}[source]
    for slug in slugs_for(name):
        status, html = await _get(session, source, base + slug)
        if status == 200:
            return {"codes": parse(html, slug)[:MAX_CODES]}
        if status not in (404, 410):
            return None
    return {"codes": []}


async def read_source(source, name):
    """Codici del negozio letti ora da una fonte, o None se la fonte non risponde."""
    async with new_session() as session:
        if source == "hotdeals":
            return await _read_hotdeals(session, name)
        return await _read_editorial(session, source, name)


def web_search_url(name):
    return "https://duckduckgo.com/?q=" + urllib.parse.quote_plus(f"codice sconto {name}")
