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
    """Il sito di un link; vuoto se contiene anche nome utente o porta (a.co:x@altrosito.it non è a.co)."""
    netloc = urllib.parse.urlparse(u).netloc.lower()
    return netloc if re.fullmatch(r"[a-z0-9.-]+", netloc) else ""


def is_amazon(u):
    h = _host(u)
    return bool(AMAZON_HOSTS.search(h)) or h in SHORT_HOSTS


def short_name(title):
    """I titoli Amazon sono lunghissimi: si tiene la parte iniziale, quella con marca e modello."""
    t = S.clean_text(title)
    t = re.split(r"\s[-–|]\s|,|\(|\[", t)[0]
    # Parole di collegamento ("SSD Interno 990 da 2TB"): su Idealo non ci sono e rovinano la ricerca.
    words = [w for w in t.split() if w.lower() not in FILLER]
    return " ".join(words[:9])


FILLER = {"da", "di", "del", "della", "per", "con", "e", "il", "la", "lo", "le", "un", "una",
          "interno", "interna", "for", "with", "and", "the"}


def _model_tokens(name):
    """Le parole con numeri (modello, capacità): devono esserci anche nel prodotto scelto."""
    return [re.sub(r"[^a-z0-9]", "", w.lower()) for w in name.split() if re.search(r"\d", w)]


def _keeps_model(name, candidate):
    c = re.sub(r"[^a-z0-9]", "", candidate.lower())
    return all(t in c for t in _model_tokens(name) if t)


def name_from_amazon_url(u):
    """Il nome dalla parte descrittiva del link: amazon.it/Crucial-P310-2TB-.../dp/B0... -> 'Crucial P310 2TB ...'."""
    path = urllib.parse.urlparse(u).path
    m = re.match(r"/([^/]+)/(?:dp|gp/product)/[A-Z0-9]{10}", path)
    if not m:
        return None
    slug = urllib.parse.unquote(m.group(1))
    return short_name(slug.replace("-", " "))


URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)
WISHLIST_RE = re.compile(r"/(hz/wishlist/ls|gp/registry/wishlist|hz/wishlist/genericItemsPage)/")


def extract_url(text):
    """Il primo link in un testo (es. il messaggio di condivisione dell'app Amazon: «Dai un'occhiata… https://amzn.eu/d/…»)."""
    m = URL_RE.search(text or "")
    return m.group(0).rstrip(".,;)") if m else None


def asin_from_url(u):
    m = re.search(r"/(?:dp|gp/product|gp/aw/d|d)/([A-Z0-9]{10})(?:[/?#]|$)", urllib.parse.urlparse(u).path + "/")
    return m.group(1) if m and re.search(r"\d", m.group(1)) else None


async def expand_short(session, u):
    """Link corto (amzn.eu, amzn.to, a.co) -> indirizzo di arrivo, senza aprire la pagina del prodotto."""
    for _ in range(3):
        if _host(u) not in SHORT_HOSTS:
            break
        try:
            r = await session.get(u, timeout=S.TIMEOUT, allow_redirects=False, headers=S.HEADERS)
        except Exception:
            return None
        loc = r.headers.get("location")
        if not loc:
            return None
        u = urllib.parse.urljoin(u, loc)
    return u


_asin_names = {}


def _clean_amazon_title(t):
    t = S.clean_text(t)
    t = re.sub(r"^(?:Amazon\.[a-z.]+|Amazon)\s*:\s*(?:Buy\s+)?", "", t, flags=re.I)
    t = re.sub(r"\s*[:|-]\s*Amazon\.?[a-z.]*.*$", "", t, flags=re.I)
    return short_name(t)


async def name_from_asin(session, asin):
    """Link senza nome (es. amazon.it/dp/B0…): il nome si ricava cercando il codice Amazon sul web,
    dai titoli delle pagine Amazon che lo contengono. Nessuna pagina Amazon viene aperta."""
    if asin in _asin_names:
        return _asin_names[asin]
    if len(_asin_names) > 500:
        _asin_names.clear()
    try:
        results, ok = await S.web_search_ex(session, asin)
    except Exception:
        return None
    amz = [r for r in results if AMAZON_HOSTS.search(_host(r["url"])) and asin in r["url"]]
    amz.sort(key=lambda r: not _host(r["url"]).endswith("amazon.it"))  # prima il titolo italiano
    for r in amz:
        name = _clean_amazon_title(r["title"])
        if len(name) >= 3:
            _asin_names[asin] = name
            return name
    if ok:
        _asin_names[asin] = None  # i motori hanno risposto ma il codice non è indicizzato
    return None


async def name_from_link(session, u):
    """Link Amazon (lungo o corto) -> nome del prodotto, oppure None."""
    if _host(u) in SHORT_HOSTS:
        u = await expand_short(session, u)
        if not u:
            return None
    if not is_amazon(u):
        return None
    name = name_from_amazon_url(u)
    if name:
        return name
    asin = asin_from_url(u)
    return await name_from_asin(session, asin) if asin else None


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
    if not is_amazon(url) or not WISHLIST_RE.search(url):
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
    url = extract_url(line)
    if not url:
        # Un titolo Amazon incollato per intero è troppo lungo per cercarlo: si tiene marca e modello.
        return short_name(line) if len(line.split()) > 9 or "," in line else line[:120]
    return await name_from_link(session, url)


# ---------- abbinamento con Idealo ----------

def _attempts(name):
    """Prima il nome intero, poi sempre più corto (marca e modello): i titoli Amazon contengono
    parole tecniche (Gen4, NVMe, Wireless…) che su Idealo non compaiono nel nome."""
    words = name.split()
    out = [name] + [" ".join(words[:k]) for k in (5, 4, 3, 2) if k < len(words)]
    # Variante con marca + sole parole con numeri ("Samsung SSD 990 2TB" -> "Samsung 990 2TB").
    nums = [w for w in words[1:] if re.search(r"\d", w)]
    if nums:
        out.insert(1, " ".join([words[0]] + nums))
    return [a for a in dict.fromkeys(out) if len(a) >= 3]


async def match(name, sem):
    """Cerca il prodotto su Idealo e sceglie il modello più vicino."""
    async with sem:
        async with S.new_session() as session:
            for i, q in enumerate(_attempts(name)):
                # Con un nome accorciato il modello va comunque rispettato: 990 non deve diventare 980.
                found = [o for o in await S.idealo_search(session, q) if _keeps_model(name, o["name"])]
                ok = [(not S.same_product(q, o["name"]), S.extra_words(name, o["name"]), i, o) for i, o in enumerate(found)
                      if S.same_product(q, o["name"]) or (S.relevant(q, o["name"]) and not S.is_accessory(q, o["name"]))]
                # Il modello con meno parole in più rispetto al nome (niente edizioni speciali se c'è quello base).
                ok.sort(key=lambda c: (c[1], c[0], c[2]))
                best = ok[0][3] if ok else None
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
        url = extract_url(value) or value.split()[0]
        if _host(url) in SHORT_HOSTS:  # anche la lista desideri può essere condivisa con un link corto
            async with S.new_session() as session:
                url = await expand_short(session, url) or url
        if not WISHLIST_RE.search(url) and is_amazon(url):
            mode = "text"  # è il link di un prodotto, non di una lista: lo si legge come riga incollata
        else:
            names = [short_name(t) for t in await read_wishlist(url)]
    if mode != "link":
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
