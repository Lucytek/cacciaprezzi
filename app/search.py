"""Ricerca offerte: scoperta pagine, lettura negozi, filtro, punteggio.

Pensato per consumare poco: nessun browser, richieste HTTP in parallelo
con impronta di Chrome (curl_cffi) e parser HTML in C (lexbor).
"""
import asyncio
import base64
import json
import os
import re
import time
import urllib.parse

from curl_cffi.requests import AsyncSession
from selectolax.lexbor import LexborHTMLParser as HTML

from . import ai, ebay

HEADERS = {"Accept-Language": "it-IT,it;q=0.9,en;q=0.5"}
TIMEOUT = 15
MAX_PAGES = 14          # pagine prodotto lette per ricerca
MAX_CATS = 2            # pagine categoria lette per proporre modelli
MAX_OPTIONS = 16        # modelli proposti al massimo
CONCURRENCY = 6         # richieste contemporanee

# Siti che bloccano le richieste senza browser: inutile scaricarli.
BLOCKED = ("trovaprezzi.it", "amazon.", "ebay.", "euronics.it", "eprice.it", "kelkoo.")
# Siti che non vendono (recensioni, forum, social, video).
NOT_SHOPS = ("youtube.", "reddit.", "facebook.", "instagram.", "tiktok.", "wikipedia.",
             "twitter.", "x.com", "hwupgrade.", "tomshw.", "dday.it", "pinterest.", "duckduckgo.",
             "bing.com", "aranzulla.", "fanpage.", "subito.it", "/magazine/",
             # Siti all'ingrosso per aziende: prezzi per grandi quantità, non per chi compra un pezzo.
             "alibaba.", "made-in-china.", "globalsources.", "dhgate.")
EXTRA_EU = ("aliexpress.", "temu.", "shein.", "banggood.", "wish.com", "dhgate.",
            "gearbest.", "geekbuying.", "tomtop.")
EU_TLD = (".de", ".fr", ".es", ".nl", ".be", ".at", ".pt", ".ie", ".pl", ".se", ".dk",
          ".fi", ".cz", ".sk", ".si", ".hr", ".lu", ".gr", ".ro", ".bg", ".hu", ".lt",
          ".lv", ".ee", ".mt", ".cy", ".eu")
AGGREGATORS = {"pangoly.com": "Pangoly", "tracciaprezzo.it": "Amazon.it"}

_num = re.compile(r"(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})|\d+(?:[.,]\d{1,2})?)")


def parse_eur(text):
    """'€ 1.234,56' -> 1234.56"""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    m = _num.search(str(text).replace(" ", " "))
    if not m:
        return None
    s = m.group(1)
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def domain(url):
    d = urllib.parse.urlparse(url).netloc.lower()
    return d[4:] if d.startswith("www.") else d


def region_of(url):
    d = domain(url)
    if any(x in d for x in EXTRA_EU):
        return "extra-UE"
    if d.endswith(".it") or "idealo.it" in d:
        return "IT"
    if d.endswith(EU_TLD):
        return "UE"
    return "?"


# ---------- pertinenza ----------

def clean_text(s):
    return re.sub(r"\s+", " ", str(s or "").replace("­", "").replace("​", "")).strip()


def _norm(s):
    s = clean_text(s).lower()
    s = re.sub(r"(\d)\s+(tb|gb|mb|mah|w|hz|mm|cm|kg|g|ml|l|pollici|\")\b", r"\1\2", s)
    return s


def tokens(s):
    return [t for t in re.split(r"[^a-z0-9àèéìòù+]+", _norm(s)) if t]


def query_key(q):
    return " ".join(sorted(set(tokens(q))))


VARIANTS = {"plus", "pro", "max", "mini", "ultra", "lite", "fe", "neo", "slim", "xl", "super", "ti"}
STOP = {"con", "per", "della", "delle", "dello", "the", "and", "and", "nuovo", "nuova", "originale"}


def variant_conflict(qt, title):
    """True se il titolo è un'altra variante del modello cercato.
    - Una variante scritta nella ricerca (es. "Plus") deve esserci anche nel titolo.
    - Una variante in più nel titolo conta solo se viene subito dopo il modello cercato
      (entro 2 parole da un numero di modello o dall'ultima parola cercata): "4080 Super", "iPhone 16 Pro",
      "990 EVO Plus". Non conta se fa parte del nome: "Super Star Destroyer", "Super Mario", "Pro Evolution"."""
    tl = tokens(title)
    qv = VARIANTS.intersection(qt)
    if qv - set(tl):
        return True
    extra = VARIANTS.intersection(tl) - qv
    if not extra:
        return False
    # I numeri di catalogo lunghi (5+ cifre, es. set LEGO 75457) sono seguiti dal nome, non da varianti:
    # non fanno da riferimento. I numeri di modello corti (4080, 16, 990) sì.
    def is_catalog(t):
        return t.isdigit() and len(t) >= 5
    anchors = {t for t in qt if re.search(r"\d", t) and not is_catalog(t)}
    if not is_catalog(qt[-1]):
        anchors.add(qt[-1])
    for i, t in enumerate(tl):
        if t in extra and any(tl[j] in anchors for j in range(max(0, i - 2), i)):
            return True
    return False


UNIT_WORDS = {"tazze", "tazza", "cups", "cup", "pezzi", "pz", "pcs", "pack"}


def extra_words(query, name):
    """Quante parole ha il nome in più rispetto alla ricerca: a parità di pertinenza si preferisce
    il modello base ("Moka Express 3") alle edizioni speciali ("Moka Express Stranger Things 3 tazze")."""
    # Contano solo le parole senza cifre (nomi di edizione, colori): "2280" o "MZ-V9V2T0BW" sono dati tecnici.
    qt = set(tokens(query))
    return sum(1 for t in tokens(name)
               if t not in qt and t not in STOP and t not in UNIT_WORDS and not re.search(r"\d", t))


def short_query(q):
    """Marca + parole con numeri ("Nifeliz 1225 Set costruzione locomotive" -> "Nifeliz 1225"):
    si usa quando il nome completo non trova offerte (es. negozi esteri che descrivono il prodotto in altre lingue).
    None se non c'è un modello con numeri o se il nome è già corto."""
    words = q.split()
    tech = [w for w in words[1:] if re.search(r"\d", w)]
    # Serve un vero codice di modello (es. 1225, P310, 75382): non bastano "3", "3S" o una capacità come "2TB".
    unit = re.compile(r"^\d+([.,]\d+)?(tb|gb|mb|w|mah|mm|cm|ml|l|kg|g|pz|pcs|pezzi|v|hz)?$", re.I)
    model = [w for w in tech if len(re.sub(r"\W", "", w)) >= 3 and not (unit.match(w) and not w.isdigit())]
    if not model or len(words) <= len(tech) + 1:
        return None
    return " ".join([words[0]] + tech)


def mentions(query, title):
    """Il titolo parla dello stesso prodotto: marca (prima parola) e tutti i numeri di modello.
    Più permissivo di relevant(): serve solo a dire su quali altri siti compare il prodotto."""
    qt, tt = tokens(query), set(tokens(title))
    tech = [t for t in qt if re.search(r"\d", t)]
    return bool(qt) and qt[0] in tt and (all(t in tt for t in tech) if tech else relevant(query, title))


def relevant(query, title):
    """Il titolo deve contenere tutti i token 'tecnici' (con cifre) e la maggior parte degli altri."""
    qt = tokens(query)
    tt = set(tokens(title))
    tjoined = " ".join(tokens(title))
    if not qt:
        return False
    tech = [t for t in qt if re.search(r"\d", t)]
    for t in tech:
        if t not in tt and t not in tjoined.replace(" ", ""):
            return False
    # Le varianti distinguono modelli diversi: "990 EVO" non è "990 EVO Plus".
    if variant_conflict(qt, title):
        return False
    words = [t for t in qt if t not in tech and len(t) > 2 and t not in STOP]
    if not words:
        return True
    hit = sum(1 for t in words if t in tt or t in tjoined)
    # Con un codice modello preciso (es. AF100, CT2000P310) bastano poche parole descrittive.
    has_model = any(re.search(r"[a-z]", t) and re.search(r"\d", t) and len(t) >= 4 for t in tech)
    return hit / len(words) >= (0.3 if has_model else 0.6)


_cap = re.compile(r"\b(\d+(?:[.,]\d+)?)(tb|gb)\b")


def _caps(s):
    return {m.group(1).replace(",", ".") + m.group(2) for m in _cap.finditer(_norm(s))}


ACCESSORY = re.compile(
    r"unit[aà] disco|disc drive|custodi[ae]|\bcover\b|\bcavo\b|caricator|pellicol|vetro temperato|"
    r"\bsupporto\b|ricambi|adattator|\bskin\b|\bborsa\b|adesiv|stazione di ricarica|base di ricarica|"
    r"\bstand\b|staffa|telecomando|compatibile con|\bper (?:ps5|ps4|iphone|ipad|samsung|playstation|xbox|switch|macbook)\b|"
    r"\bdissipatore\b|\bheatsink\b|\bcase esterno\b|\benclosure\b|\bcartuccia\b|\bfiltro\b|\bguarnizion|"
    # Teche, vetrine, istruzioni sciolte e kit luci per set da collezione (LEGO e simili)
    r"\bteca\b|vetrin|display case|showcase|plexiglas|espositor|solo (?:le )?istruzioni|instructions only|only instructions|"
    r"kit (?:di )?luci|kit (?:di )?illuminazione|light(?:ing)? kit|led kit|\bper (?:il )?(?:set )?lego\b|\bmoc\b", re.I)


def is_accessory(q, title):
    m = ACCESSORY.search(title or "")
    return bool(m) and not ACCESSORY.search(q)


def keep_offer(q, page_name, offer_title):
    """Tiene un'offerta se il suo titolo corrisponde, oppure se la pagina corrisponde
    e il titolo non indica una versione diversa (es. 256GB invece di 128GB).
    Scarta gli accessori se non li hai cercati."""
    if is_accessory(q, offer_title):
        return False
    if relevant(q, offer_title):
        return True
    if not relevant(q, page_name + " " + offer_title):
        return False
    qc, oc = _caps(q), _caps(offer_title)
    if qc and oc and not (qc & oc):
        return False
    # Un numero di modello diverso nel titolo (es. "iPhone 14" cercando "iPhone 16") esclude l'offerta.
    qn = {t for t in tokens(q) if t.isdigit()}
    on = {t for t in tokens(offer_title) if t.isdigit() and 1 <= len(t) <= 5}
    if qn and on and not (qn & on):
        return False
    return not variant_conflict(tokens(q), offer_title)


# ---------- rete ----------

class Fetcher:
    def __init__(self):
        self.sem = asyncio.Semaphore(CONCURRENCY)

    async def get(self, session, url, **kw):
        async with self.sem:
            try:
                r = await session.get(url, timeout=TIMEOUT, headers=HEADERS, **kw)
                if r.status_code != 200:
                    return None
                return r.text
            except Exception:
                return None


fetcher = Fetcher()


def new_session():
    return AsyncSession(impersonate="chrome")


# ---------- scoperta pagine ----------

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


_ddg_pause_until = 0.0   # se DuckDuckGo ci blocca, lo lasciamo stare per un po' (insistere allunga il blocco)
DDG_PAUSE = 30 * 60


async def web_search_ex(session, q):
    """Ricerca web. Restituisce (risultati, motori_raggiungibili)."""
    global _ddg_pause_until
    qq = urllib.parse.quote_plus(q)
    res, reached = [], False
    if time.time() >= _ddg_pause_until:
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


async def web_search(session, q):
    return (await web_search_ex(session, q))[0]


async def idealo_search(session, q):
    """Ricerca interna di Idealo: elenco di modelli con prezzo minimo (fonte principale, non dipende dai motori).
    Se la frase completa non dà risultati, riprova con marca e modello (es. "ninja af100")."""
    tk = tokens(q)
    tech = [t for t in tk if re.search(r"\d", t)]
    tries = [q]
    if len(tk) > 2:
        tries.append(" ".join(tk[-2:]))
    if tech and len(tk) > len(tech):
        idx = tk.index(tech[0])
        tries.append(" ".join(tk[max(0, idx - 1):idx] + tech))
    for attempt in dict.fromkeys(tries):
        html = await fetcher.get(session, "https://www.idealo.it/risultati.html?q=" + urllib.parse.quote_plus(attempt))
        if not html:
            continue
        try:
            items = parse_idealo_category(html)
        except Exception:
            items = []
        if items:
            return items
    return []


async def discover(session, q, titles=None, info=None):
    """Pagine da leggere trovate col motore di ricerca. Se si passa un dizionario `titles`,
    viene riempito con il titolo del risultato di ogni pagina: spesso contiene il codice del prodotto
    che la pagina stessa non riporta nel nome (es. lego.com: "Super Star Destroyer Executor" senza 75457).
    Se si passa `info`, riceve "reached" (motori raggiungibili) e "elsewhere": i siti che hanno il prodotto
    ma non si possono leggere (Amazon, AliExpress…), per spiegare all'utente dove si trova."""
    # Una sola ricerca web, per trovare negozi fuori da Idealo (i motori limitano chi cerca troppo).
    found, reached = await web_search_ex(session, f"{q} prezzo")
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


def parse_idealo_category(html):
    """Legge i modelli elencati in una pagina categoria/lista di Idealo."""
    doc = HTML(html)
    out = []
    for it in doc.css('[data-testid="result-item"]'):
        a = it.css_first('[data-testid="resultItemLink"] a') or it.css_first("a[href*='/confronta-prezzi/']")
        t = it.css_first('[data-testid="product-summary-title"]')
        if not a or not t:
            continue
        url = a.attributes.get("href", "")
        if url.startswith("/"):
            url = "https://www.idealo.it" + url
        if "/confronta-prezzi/" not in url:
            continue
        summ = it.css_first('[data-testid="unit-product-summary"]')
        pinfo = it.css_first('[data-testid="detailed-price-info"]')
        ptxt = clean_text(pinfo.text()) if pinfo else ""
        m = re.search(r"(\d+)\s*offert", ptxt)
        # Il prezzo è il numero dopo il simbolo €, non il conteggio delle offerte ("1 offerta€ 1.074,00").
        pm = re.findall("€\\s*(\\d{1,3}(?:\\.\\d{3})*(?:,\\d{1,2})?)", ptxt)
        img = it.css_first('[data-testid="result-item-image"] img') or it.css_first("img")
        name = clean_text(t.text())
        out.append({
            "name": name,
            "desc": clean_text(summ.text())[len(name):][:140] if summ else "",
            "price_from": parse_eur(pm[-1]) if pm else None,
            "offers": int(m.group(1)) if m else None,
            "image": img.attributes.get("src") if img else None,
            "url": url.split("?")[0],
        })
    return out


async def read_category(session, url):
    html = await fetcher.get(session, url)
    if not html:
        return []
    try:
        return parse_idealo_category(html)
    except Exception:
        return []


# ---------- lettura pagine ----------

def _jsonld(doc):
    for sc in doc.css('script[type="application/ld+json"]'):
        try:
            data = json.loads(sc.text())
        except Exception:
            continue
        stack = [data]
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack.extend(x)
            elif isinstance(x, dict):
                t = x.get("@type")
                if t == "Product" or (isinstance(t, list) and "Product" in t):
                    yield x
                stack.extend(v for v in x.values() if isinstance(v, (dict, list)))


def _image(doc, prod=None):
    if prod:
        img = prod.get("image")
        if isinstance(img, list):
            img = img[0] if img else None
        if isinstance(img, dict):
            img = img.get("url")
        if isinstance(img, str) and img.startswith("http"):
            return img
    m = doc.css_first('meta[property="og:image"]')
    return m.attributes.get("content") if m else None


def _rating(prod):
    ar = prod.get("aggregateRating") if prod else None
    if not isinstance(ar, dict):
        return None, None
    try:
        v = float(ar.get("ratingValue"))
        best = float(ar.get("bestRating") or 5)
        c = int(float(ar.get("ratingCount") or ar.get("reviewCount") or 0))
        return round(v / best * 5, 1), c
    except (TypeError, ValueError):
        return None, None


def parse_idealo(url, html):
    doc = HTML(html)
    prod = next(_jsonld(doc), None)
    h1 = doc.css_first("h1")
    # L'h1 contiene anche la variante (es. "2TB"), il nome nei dati strutturati no.
    name = (h1.text() if h1 else "") or (prod or {}).get("name") or ""
    name = re.sub(r"\s+", " ", name).strip()
    prating, pcount = _rating(prod)
    page = {"name": name, "image": _image(doc, prod), "rating": prating, "rating_count": pcount,
            "url": url, "source": "idealo"}
    offers = []
    for li in doc.css("li.productOffers-listItem"):
        try:
            mt = json.loads(li.attributes.get("data-mtrx-click") or "{}")
        except Exception:
            mt = {}
        shop = mt.get("shop_name") or ""
        t = li.css_first(".productOffers-listItemTitleInner")
        p = li.css_first(".productOffers-listItemOfferPrice")
        price = parse_eur(p.text() if p else None)
        if not shop or price is None:
            continue
        ship_n = li.css_first(".productOffers-listItemOfferShippingDetails")
        ship_txt = ship_n.text().strip() if ship_n else ""
        total = parse_eur(ship_txt) if "incl" in ship_txt.lower() else None
        if total is None and ("gratuit" in ship_txt.lower() or "gratis" in ship_txt.lower()):
            total = price
        shop_col = li.css_first('[data-offerlist-column="shop"]')
        rating = count = None
        if shop_col:
            nums = re.findall(r"\d+(?:,\d)?", shop_col.text())
            if nums and "," in nums[0]:
                rating = float(nums[0].replace(",", "."))
                count = int(nums[1]) if len(nums) > 1 and nums[1].isdigit() else None
            elif nums and nums[0].isdigit():
                count = int(nums[0])
        dl = li.css_first('[data-offerlist-column="delivery"]')
        a = li.css_first("a.productOffers-listItemOfferCtaLeadout") or li.css_first("a")
        href = a.attributes.get("href", "") if a else ""
        if href.startswith("/"):
            href = "https://www.idealo.it" + href
        offers.append({
            "shop": shop, "title": re.sub(r"\s+", " ", t.text()).strip() if t else name,
            "price": price, "total": total if total is not None else price,
            "shipping_known": total is not None, "shop_rating": rating, "shop_ratings": count,
            "delivery": re.sub(r"\s+", " ", dl.text()).strip() if dl else "",
            "url": href or url, "region": "IT" if shop.endswith(".it") else region_of("https://" + shop),
            "via": "Idealo",
        })
    return page, offers


def parse_generic(url, html):
    doc = HTML(html)
    d = domain(url)
    out_pages, offers = [], []
    for prod in _jsonld(doc):
        name = re.sub(r"\s+", " ", str(prod.get("name") or "")).strip()
        if not name:
            continue
        prating, pcount = _rating(prod)
        raw = prod.get("offers")
        lst = raw if isinstance(raw, list) else [raw] if isinstance(raw, dict) else []
        for o in lst[:3]:
            if not isinstance(o, dict):
                continue
            cur = (o.get("priceCurrency") or "EUR").upper()
            if cur != "EUR":
                continue
            agg = o.get("@type") == "AggregateOffer"
            price = parse_eur(o.get("lowPrice") if agg else (o.get("price") or (o.get("priceSpecification") or {}).get("price")))
            if not price:
                continue
            avail = str(o.get("availability") or "")
            if "OutOfStock" in avail or "Discontinued" in avail:
                continue
            seller = o.get("seller") if isinstance(o.get("seller"), dict) else {}
            shop = AGGREGATORS.get(d) or seller.get("name") or d
            ship = None
            sd = o.get("shippingDetails")
            if isinstance(sd, list):
                sd = sd[0] if sd else None
            if isinstance(sd, dict):
                ship = parse_eur((sd.get("shippingRate") or {}).get("value"))
            offers.append({
                "shop": shop, "title": name, "price": price,
                "total": round(price + ship, 2) if ship is not None else price,
                "shipping_known": ship is not None, "shop_rating": None, "shop_ratings": None,
                "delivery": "", "url": url, "region": "IT" if d in AGGREGATORS else region_of(url),
                "via": ("prezzo minimo rilevato da " + d) if agg else d,
                "aggregate": agg,
            })
        out_pages.append({"name": name, "image": _image(doc, prod), "rating": prating,
                          "rating_count": pcount, "url": url, "source": d})
        break
    if not offers:
        m = doc.css_first('meta[property="product:price:amount"]') or doc.css_first('meta[property="og:price:amount"]')
        t = doc.css_first('meta[property="og:title"]')
        if m and t:
            price = parse_eur(m.attributes.get("content"))
            name = t.attributes.get("content", "")
            if price:
                offers.append({"shop": d, "title": name, "price": price, "total": price,
                               "shipping_known": False, "shop_rating": None, "shop_ratings": None,
                               "delivery": "", "url": url, "region": region_of(url), "via": d})
                out_pages.append({"name": name, "image": _image(doc), "rating": None,
                                  "rating_count": None, "url": url, "source": d})
    return (out_pages[0] if out_pages else None), offers


async def read_page(session, url):
    html = await fetcher.get(session, url)
    if not html:
        return None, []
    try:
        if "idealo.it/confronta-prezzi/" in url:
            return parse_idealo(url, html)
        return parse_generic(url, html)
    except Exception:
        return None, []
    finally:
        del html


# ---------- punteggio ----------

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


USED = re.compile(r"ricondizionat|usat[oa]|refurbish|reconditioned|seconda mano|second hand|grado [abc]\b|outlet usato", re.I)


def is_used(text):
    return bool(USED.search(text or ""))


def clean_shop(s):
    s = re.sub(r"/(it|it-it)$", "", s.strip())
    return s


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


def page_hint(q, name, url, result_title):
    """Se il nome della pagina non basta a riconoscere il prodotto (manca il codice o il modello)
    ma il titolo del risultato di ricerca o l'indirizzo lo contengono, restituisce quel testo da affiancare
    al nome. Esempio: lego.com chiama il set 75457 solo "Super Star Destroyer Executor"."""
    if relevant(q, name):
        return ""
    if result_title and relevant(q, result_title) and not is_accessory(q, result_title):
        return result_title[:120]
    slug = urllib.parse.urlparse(url).path.rsplit("/", 1)[-1]
    slug = re.sub(r"\.(html?|php|aspx)$", "", slug).replace("-", " ").replace("_", " ")
    if slug and relevant(q, slug) and not is_accessory(q, slug):
        return slug[:120]
    return ""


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


def _is_idealo_product(u):
    return bool(u) and urllib.parse.urlparse(u).netloc.endswith("idealo.it") and "/confronta-prezzi/" in u


async def search(q, url=None):
    """url: pagina Idealo di un modello scelto tra le opzioni (facoltativa)."""
    t0 = time.time()
    url = url if _is_idealo_product(url) else None
    want_used = is_used(q)
    async with new_session() as session:
        web_titles, web_info = {}, {}
        found, (web_urls, cats), (ebay_offers, ebay_abroad) = await asyncio.gather(
            idealo_search(session, q), discover(session, q, web_titles, web_info), ebay.search_ex(q, want_used))
        # Modelli Idealo il cui nome corrisponde alla ricerca: le loro pagine danno le offerte dei negozi.
        if url:
            picks = [url]
        else:
            good = [o for o in found
                    if relevant(q, o["name"]) and not is_accessory(q, o["name"])
                    and (want_used or not is_used(o["name"]))]
            # Prima i modelli più vicini a quanto cercato (meno parole in più), poi l'ordine di Idealo.
            good.sort(key=lambda o: extra_words(q, o["name"]))
            picks = [o["url"] for o in good][:3]
        urls = list(dict.fromkeys(picks + web_urls))[:MAX_PAGES]
        results = await asyncio.gather(*(read_page(session, u) for u in urls),
                                       *(read_category(session, c) for c in cats))
    pages, cat_lists = results[:len(urls)], [found] + list(results[len(urls):])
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


COUNTRIES = {"US": "Stati Uniti", "JP": "Giappone", "CN": "Cina", "HK": "Hong Kong", "GB": "Regno Unito",
             "CH": "Svizzera", "KR": "Corea del Sud", "TW": "Taiwan", "CA": "Canada", "AU": "Australia",
             "TR": "Turchia", "NO": "Norvegia", "UA": "Ucraina", "IL": "Israele", "SG": "Singapore",
             "IN": "India", "RS": "Serbia", "TH": "Thailandia", "MY": "Malesia", "VN": "Vietnam",
             "AE": "Emirati Arabi", "MX": "Messico", "BR": "Brasile", "NZ": "Nuova Zelanda", "SM": "San Marino"}


def explain_empty(q, want_used, abroad, web_info, dropped, before_ai, options):
    """Perché una ricerca non ha offerte: un motivo da mostrare al posto del semplice "nessun risultato"."""
    abroad = [a for a in abroad if mentions(q, a["title"]) and not is_accessory(q, a["title"])
              and (want_used or not (is_used(a["title"]) or is_used(a["condition"])))]
    by_country = {}
    for a in abroad:
        c = by_country.setdefault(a["country"], {"country": COUNTRIES.get(a["country"], a["country"]),
                                                  "count": 0, "from": a["total"], "url": a["url"]})
        c["count"] += 1
        if a["total"] < c["from"]:
            c["from"], c["url"] = a["total"], a["url"]
    countries = sorted(by_country.values(), key=lambda c: (-c["count"], c["from"]))[:4]
    elsewhere = (web_info.get("elsewhere") or [])[:4]
    sites = ", ".join(e["site"] for e in elsewhere)
    if before_ai:
        code, title, text = ("ai", "Nessuna offerta per questo modello esatto",
                             "Il controllo AI ha escluso tutte le offerte trovate: erano di un modello, "
                             "una capacità o una variante diversa.")
    elif countries:
        names = ", ".join(c["country"] for c in countries)
        code, title, text = ("extra_ue", "Non venduto in Italia o nell'UE",
                             f"Lo vendono solo negozi fuori dall'Unione Europea ({names}). Le offerte non sono "
                             "mostrate perché l'app cerca solo venditori in Italia e nell'UE.")
    elif dropped["used"]:
        code, title, text = ("usato", "Trovato solo usato o ricondizionato",
                             "Ci sono offerte, ma nessuna di prodotto nuovo. Per vederle aggiungi "
                             "\"usato\" o \"ricondizionato\" alla ricerca.")
    elif dropped["accessory"]:
        code, title, text = ("accessori", "Trovati solo accessori o ricambi",
                             "I negozi hanno solo accessori, custodie o ricambi per questo prodotto, "
                             "non il prodotto stesso.")
    elif elsewhere:
        only_amazon = all("amazon." in e["site"] for e in elsewhere)
        code, title, text = ("siti_chiusi", "Lo vende solo Amazon" if only_amazon else
                             "Venduto solo su siti che non si possono leggere",
                             f"Il prodotto compare su {sites}, ma questi siti non permettono di leggere "
                             "i prezzi in automatico. Puoi controllarli aprendo i link.")
    elif options:
        code, title, text = ("altri_modelli", "Trovati solo modelli diversi",
                             "Nessun negozio ha il modello esatto. Sotto trovi i modelli più vicini.")
    else:
        code, title, text = ("nessuno", "Nessun negozio lo vende",
                             "Non risulta in vendita in nessun negozio italiano o europeo. Controlla il nome "
                             "o prova con marca e modello.")
    if not web_info.get("reached", True):
        text += " La ricerca web è in pausa per troppe richieste: il risultato potrebbe essere incompleto."
    return {"code": code, "title": title, "text": text, "abroad": countries,
            "elsewhere": elsewhere if code != "ai" else [], "partial": not web_info.get("reached", True)}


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


async def recheck(urls, q):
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
        offers, _ = await ai_filter(q, offers, AI_BACKGROUND_TIMEOUT)
    offers = score_offers(dedupe(offers, want_used))
    idealo_read = any(page and page.get("source") == "idealo" for page, _ in pages)
    return cheapest_reliable(offers), amazon_offer(offers), idealo_read


def amazon_offer(offers):
    """L'offerta venduta da Amazon.it letta da Idealo. Esclusi i venditori esterni (amazon-marketplace.it),
    che cambiano di continuo, e i prezzi Amazon riportati da altri siti, che possono essere vecchi."""
    return next((o for o in offers if o["shop"].lower() == "amazon.it" and o.get("via") == "Idealo"
                 and not o.get("suspicious")), None)


AI_SEARCH_TIMEOUT = float(os.environ.get("AI_SEARCH_TIMEOUT", "12"))
AI_BACKGROUND_TIMEOUT = float(os.environ.get("AI_BACKGROUND_TIMEOUT", "90"))


_code_re = re.compile(r"\b[A-Za-z0-9][A-Za-z0-9-]{5,24}\b")


def product_codes(title):
    """Codici produttore nel titolo: lettere e cifre insieme, almeno 6 caratteri (es. CT2000P310SSD8, MZ-V9S2T0BW).
    Esclude capacità e misure come 2000GB o 6000MHz."""
    out = set()
    for c in _code_re.findall(title or ""):
        u = c.upper().strip("-")
        if not (re.search(r"[A-Z]", u) and re.search(r"\d", u)):
            continue
        if re.fullmatch(r"\d+(GB|TB|MB|MHZ|MTS|MT|W|MAH|HZ|MM|CM|ML|GEN\d)", u) or re.fullmatch(r"(DDR|PCIE|GEN|USB)\d.*", u):
            continue
        out.add(u.replace("-", ""))
    return out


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


def cheapest_reliable(offers):
    """Prezzo più basso escludendo le offerte sospette (se ce ne sono di normali)."""
    pool = [o for o in offers if not o.get("suspicious")] or offers
    return min(pool, key=lambda o: o["total"]) if pool else None


# ---------- storico passato (prezzi Amazon.it da tracciaprezzo.it) ----------
# Le pagine prodotto /p/ di tracciaprezzo.it sono pubbliche e consentite dal loro robots.txt
# (la loro ricerca interna no): la pagina si trova con un motore di ricerca, una volta sola per prodotto.

def parse_tracciaprezzo(html):
    """Estrae le date e i prezzi del grafico pubblicato nella pagina."""
    i = html.find("new Chart")
    if i < 0:
        return []
    blob = html[i:html.find("</script>", i)]
    lab = re.search(r"labels:(\[.*?\])", blob)
    dat = re.search(r"data:(\[[-\d.,\s null]*\])", blob)
    if not lab or not dat:
        return []
    try:
        labels = json.loads(lab.group(1))
        data = json.loads(dat.group(1))
    except ValueError:
        return []
    pts = []
    for d, p in zip(labels, data):
        if p is None:
            continue
        try:
            day = time.strptime(d.replace("\\/", "/"), "%d/%m/%y")
        except ValueError:
            continue
        pts.append({"ts": int(time.mktime(day)) + 12 * 3600, "total": round(float(p), 2)})
    # Un punto per giorno (l'ultimo), in ordine.
    by_day = {}
    for p in pts:
        by_day[p["ts"]] = p
    return [by_day[k] for k in sorted(by_day)]


def same_product(q, text):
    """Abbinamento severo per lo storico: devono esserci TUTTE le parole significative
    (marca compresa), non solo la maggior parte. Evita che "Monster energy drink" diventi "Red Bull energy drink"."""
    if not relevant(q, text):
        return False
    tt = set(tokens(text))
    joined = "".join(tokens(text))
    words = [t for t in tokens(q) if len(t) > 2 and t not in STOP and not re.search(r"\d", t)]
    return all(t in tt or t in joined for t in words)


async def find_tracciaprezzo(q):
    """(URL della pagina tracciaprezzo.it del prodotto o None, motori raggiungibili)."""
    reached_any = False
    async with new_session() as session:
        # Il secondo formato serve quando si ripiega su Bing, che spesso ignora "site:".
        for query in (f"{q} site:tracciaprezzo.it", f"tracciaprezzo {q}"):
            results, reached = await web_search_ex(session, query)
            reached_any = reached_any or reached
            for r in results:
                u = r["url"]
                if domain(u) == "tracciaprezzo.it" and "/p/" in u and same_product(q, r["title"] + " " + u.replace("-", " ")):
                    return u.split("#")[0].split("?")[0], True
    # Un "non trovato" vale solo se ha risposto DuckDuckGo: Bing da solo non sa cercare dentro un sito.
    return None, reached_any and time.time() >= _ddg_pause_until


async def amazon_history(url):
    async with new_session() as session:
        html = await fetcher.get(session, url)
    if not html:
        return None
    t = re.search(r"<title>([^<]+)</title>", html)
    return {"url": url, "title": clean_text(t.group(1)) if t else "", "points": parse_tracciaprezzo(html)}


# ---------- codici sconto ----------

_code_patterns = [
    re.compile(r"[«\"“']([A-Z0-9][A-Z0-9_-]{3,19})[»\"”']"),
    re.compile(r"(?:codice|coupon|code|usa)\s*:?\s*([A-Z][A-Z0-9]{3,19})\b"),
]
_stop = {"BLACK", "FRIDAY", "SCONTO", "CODICE", "COUPON", "EXTRA", "NOVEMBRE", "GRATIS", "CYBER", "MONDAY"}


def shop_slug(shop):
    """'mediaworld.it (MKP)' -> 'mediaworld', 'bpm-power.com' -> 'bpm-power', 'PC Componentes IT' -> 'pccomponentes'."""
    s = re.sub(r"\(.*?\)", "", shop or "").strip().lower()
    s = re.sub(r"^https?://", "", s)
    s = s[4:] if s.startswith("www.") else s
    s = s.split("/")[0]
    if "." in s:
        s = s.rsplit(".", 1)[0]
    s = re.sub(r"\s+(it|italia|italy)$", "", s)
    return re.sub(r"[^a-z0-9-]", "", s)


def parse_hotdeals(html, slug):
    """Codici dalla pagina negozio di hotdeals.com: sconto, utilizzi, data dell'ultimo utilizzo riuscito."""
    doc = HTML(html)
    out, seen = [], set()
    want = slug.replace("-", "")
    for c in doc.css("[data-code]"):
        code = (c.attributes.get("data-code") or "").strip()
        merchant = re.sub(r"[.\-]", "", (c.attributes.get("data-merchant") or "").lower())
        # La pagina può mostrare anche codici di altri negozi (box "simili"): teniamo solo quelli del negozio.
        if not code or code in seen or (merchant and want not in merchant):
            continue
        txt = clean_text(c.text())
        if re.search(r"\bscadut", txt, re.I):
            continue
        seen.add(code)
        head = txt.split("CODICE", 1)
        discount = head[0].strip()[:20] if len(head) > 1 else ""
        desc = head[1].strip() if len(head) > 1 else txt
        desc = re.split(r"\s(?:Usato \d|Verificato|Scopri il codice|Vedi dettagli)", desc, maxsplit=1)[0].strip()
        if len(desc) > 80:
            desc = desc[:80].rsplit(" ", 1)[0] + "…"
        used = c.attributes.get("data-used-times")
        verified = (c.attributes.get("data-recent-saving-on") or "")[:10] or None
        out.append({"code": code, "discount": discount, "desc": desc,
                    "used": int(used) if used and used.isdigit() else 0, "verified": verified,
                    "source": "hotdeals.com"})
    # Prima i codici usati con successo di recente, poi i più usati.
    out.sort(key=lambda x: (x["verified"] is None, -(int(x["verified"].replace("-", "")) if x["verified"] else 0), -x["used"]))
    return out


async def coupons(shops):
    """Per ogni negozio: codici da hotdeals.com (fonte diretta); se il negozio non c'è, ricerca web di riserva.
    status: 'ok' codici trovati, 'nessuno' fonti raggiunte ma niente codici, 'non_disponibile' fonti irraggiungibili."""
    shops = list(dict.fromkeys(clean_shop(s) for s in shops if s))[:3]

    async def one(session, shop):
        slug = shop_slug(shop)
        page_url = f"https://it.hotdeals.com/negozi/codice-sconto-{slug}"
        reached = False
        codes = []
        if slug:
            try:
                r = await session.get(page_url, timeout=TIMEOUT, headers=HEADERS)
                reached = r.status_code in (200, 404)
                if r.status_code == 200:
                    codes = parse_hotdeals(r.text, slug.replace("-", ""))
            except Exception:
                pass
        source_url = page_url if codes else None
        if not codes:
            results, ok = await web_search_ex(session, f"codice sconto {shop}")
            reached = reached or ok
            found = {}
            for r in results[:8]:
                txt = r["title"] + " " + r["snippet"]
                for pat in _code_patterns:
                    for c in pat.findall(txt):
                        if c in _stop or len(c) < 4 or not re.search(r"[A-Z]", c):
                            continue
                        found.setdefault(c, {"code": c, "discount": "", "desc": "", "used": 0, "verified": None,
                                             "source": domain(r["url"]), "url": r["url"]})
            codes = list(found.values())
        status = "ok" if codes else ("nessuno" if reached else "non_disponibile")
        return {"shop": shop, "codes": codes[:5], "status": status, "source_url": source_url,
                "search_url": "https://duckduckgo.com/?q=" + urllib.parse.quote_plus(f"codice sconto {shop}")}

    async with new_session() as session:
        return list(await asyncio.gather(*(one(session, s) for s in shops)))
