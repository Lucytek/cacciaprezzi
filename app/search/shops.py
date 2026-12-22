"""Lettura dei negozi: pagine di Idealo e pagine prodotto con dati strutturati."""
import json
import re
import urllib.parse

from selectolax.lexbor import LexborHTMLParser as HTML

from .common import clean_text, domain, parse_eur, region_of
from .matching import tokens
from .web import fetcher

AGGREGATORS = {"pangoly.com": "Pangoly", "tracciaprezzo.it": "Amazon.it"}


def is_idealo_product(u):
    """Solo le vere pagine prodotto di Idealo: il server le apre, quindi un indirizzo simile non deve passare."""
    return isinstance(u, str) and bool(re.match(r"https://(www\.)?idealo\.it/confronta-prezzi/[^\s\\@]+$", u))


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


async def read_category(session, url):
    html = await fetcher.get(session, url)
    if not html:
        return []
    try:
        return parse_idealo_category(html)
    except Exception:
        return []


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
