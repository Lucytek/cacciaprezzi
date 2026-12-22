"""Rete: download delle pagine e ricerca sui motori (DuckDuckGo, con Bing di riserva)."""
import asyncio
import base64
import re
import time
import urllib.parse

from curl_cffi.requests import AsyncSession
from selectolax.lexbor import LexborHTMLParser as HTML

from . import public_web
from .common import EXTRA_EU, HEADERS, TIMEOUT, clean_text, domain
from .matching import mentions

CONCURRENCY = 6         # richieste contemporanee
MAX_PAGES = 14          # pagine prodotto lette per ricerca
MAX_CATS = 2            # pagine categoria lette per proporre modelli
# Siti che bloccano le richieste senza browser: inutile scaricarli.
BLOCKED = ("trovaprezzi.it", "amazon.", "ebay.", "euronics.it", "eprice.it", "kelkoo.")
# Siti che non vendono (recensioni, forum, social, video).
NOT_SHOPS = ("youtube.", "reddit.", "facebook.", "instagram.", "tiktok.", "wikipedia.",
             "twitter.", "x.com", "hwupgrade.", "tomshw.", "dday.it", "pinterest.", "duckduckgo.",
             "bing.com", "aranzulla.", "fanpage.", "subito.it", "/magazine/",
             # Siti all'ingrosso per aziende: prezzi per grandi quantità, non per chi compra un pezzo.
             "alibaba.", "made-in-china.", "globalsources.", "dhgate.")
DDG_PAUSE = 30 * 60
_ddg_pause_until = 0.0   # se DuckDuckGo ci blocca, lo lasciamo stare per un po' (insistere allunga il blocco)


class Fetcher:
    def __init__(self):
        self.sem = asyncio.Semaphore(CONCURRENCY)

    async def get(self, session, url, **kw):
        async with self.sem:
            try:
                r = await public_web.get(session, url, timeout=TIMEOUT, headers=HEADERS, **kw)
                if r.status_code != 200:
                    return None
                return r.text
            except Exception:
                return None


fetcher = Fetcher()


# Comandi dei motori di ricerca, come "site:": farebbero scegliere a chi cerca quale sito il server deve aprire.
_OPERATORS = re.compile(r"\b(?:site|(?:all)?in(?:url|title|text|body|anchor)|url|ip|domain|hostname|filetype|ext|feed|related|link|cache)\s*:", re.I)


def plain_words(q):
    return _OPERATORS.sub(" ", q)


def new_session():
    return AsyncSession(impersonate="chrome")


def _ddg_parse(html):
    out = []
    doc = HTML(html)
    for res in doc.css(".result"):
        a = res.css_first("a.result__a")
        if not a:
            continue
        href = a.attributes.get("href", "")
        m = re.search(r"uddg=([^&]+)", href)
        url = urllib.parse.unquote(m.group(1)) if m else href
        if not url.startswith("http"):
            continue
        sn = res.css_first(".result__snippet")
        out.append({"url": url, "title": a.text().strip(), "snippet": sn.text().strip() if sn else ""})
    return out


def _ddg_lite_parse(html):
    out = []
    doc = HTML(html)
    for a in doc.css("a.result-link"):
        href = a.attributes.get("href", "")
        m = re.search(r"uddg=([^&]+)", href)
        url = urllib.parse.unquote(m.group(1)) if m else href
        if url.startswith("//"):
            url = "https:" + url
        if url.startswith("http"):
            out.append({"url": url, "title": a.text().strip(), "snippet": ""})
    snips = [td.text().strip() for td in doc.css("td.result-snippet")]
    for r, s in zip(out, snips):
        r["snippet"] = s
    return out


def _bing_parse(html):
    out = []
    doc = HTML(html)
    for li in doc.css("li.b_algo"):
        a = li.css_first("h2 a")
        if not a:
            continue
        href = a.attributes.get("href", "")
        m = re.search(r"[?&]u=a1([^&]+)", href)
        if m:
            b = m.group(1)
            try:
                href = base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode()
            except Exception:
                continue
        sn = li.css_first("p")
        out.append({"url": href, "title": a.text().strip(), "snippet": sn.text().strip() if sn else ""})
    return out


def ddg_paused():
    """True mentre DuckDuckGo è in pausa dopo un blocco."""
    return time.time() < _ddg_pause_until


async def web_search_ex(session, q):
    """Ricerca web. Restituisce (risultati, motori_raggiungibili)."""
    global _ddg_pause_until
    qq = urllib.parse.quote_plus(q)
    res, reached = [], False
    if not ddg_paused():
        html = await fetcher.get(session, "https://html.duckduckgo.com/html/?kl=it-it&q=" + qq)
        if html and "anomaly-modal" in html:
            html = None  # pagina di verifica anti-bot: non va aggirata, ci fermiamo e riproviamo più tardi
        res = _ddg_parse(html) if html else []
        if not html:
            html = await fetcher.get(session, "https://lite.duckduckgo.com/lite/?kl=it-it&q=" + qq)
            if html and "anomaly-modal" in html:
                html = None
            res = _ddg_lite_parse(html) if html else []
        if html:
            reached = True
        else:
            _ddg_pause_until = time.time() + DDG_PAUSE
    if not res:
        html = await fetcher.get(session, "https://www.bing.com/search?cc=it&setlang=it-IT&mkt=it-IT&q=" + qq)
        res = _bing_parse(html) if html else []
        reached = reached or bool(html)
    return res, reached


async def discover(session, q, titles=None, info=None):
    """Pagine da leggere trovate col motore di ricerca. Se si passa un dizionario `titles`,
    viene riempito con il titolo del risultato di ogni pagina: spesso contiene il codice del prodotto
    che la pagina stessa non riporta nel nome (es. lego.com: "Super Star Destroyer Executor" senza 75457).
    Se si passa `info`, riceve "reached" (motori raggiungibili) e "elsewhere": i siti che hanno il prodotto
    ma non si possono leggere (Amazon, AliExpress…), per spiegare all'utente dove si trova."""
    # Una sola ricerca web, per trovare negozi fuori da Idealo (i motori limitano chi cerca troppo).
    found, reached = await web_search_ex(session, f"{plain_words(q)} prezzo")
    results = [found]
    if info is not None:
        info["reached"] = reached
        info["elsewhere"] = []
    seen, urls, cats = set(), [], []
    for lst in results:
        for r in lst:
            u = r["url"].split("#")[0]
            d = domain(u)
            closed = any(b in d for b in BLOCKED) or any(x in d for x in EXTRA_EU)
            if info is not None and closed and "ebay." not in d and mentions(q, r.get("title") or "") \
                    and d not in {e["site"] for e in info["elsewhere"]}:
                info["elsewhere"].append({"site": d, "url": u})
            if u in seen or any(b in d for b in BLOCKED) or any(n in d or n in u for n in NOT_SHOPS):
                continue
            seen.add(u)
            if titles is not None:
                titles[u] = clean_text(r.get("title"))
            if "idealo.it" in d:
                if "/confronta-prezzi/" in u:
                    urls.append(u)
                elif "/cat/" in u or "/lista/" in u:
                    cats.append(u)  # pagine categoria: elenco di modelli tra cui scegliere
                continue
            urls.append(u)
    # Prima le pagine Idealo (contengono decine di negozi), poi il resto.
    urls.sort(key=lambda u: 0 if "idealo.it/confronta-prezzi/" in u else 1)
    return urls[:MAX_PAGES], cats[:MAX_CATS]
