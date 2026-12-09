"""Offerte eBay.it tramite le API ufficiali di eBay (Browse API), gratuite con un account sviluppatore.

Le chiavi stanno in data/ebay.json (escluso da git, leggibile solo dall'utente del servizio);
si inseriscono con:  ./venv/bin/python -m app.ebay_setup
Scelte: solo articoli nuovi a prezzo fisso, solo venditori in Italia o nell'Unione Europea, spedizione in Italia.
I dati dei venditori non vengono salvati: nel database resta solo "eBay.it".
"""
import base64
import json
import os
import time

from curl_cffi.requests import AsyncSession

from . import db

KEY_FILE = db.DATA / "ebay.json"
TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
SCOPE = "https://api.ebay.com/oauth/api_scope"
LIMIT = 40
EU = {"IT", "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU", "IE",
      "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK"}

_token = {"value": None, "expires": 0.0}
last_error = None  # per la sezione Server


def configured():
    return KEY_FILE.exists()


def save_keys(client_id, client_secret):
    KEY_FILE.write_text(json.dumps({"client_id": client_id.strip(), "client_secret": client_secret.strip()}))
    os.chmod(KEY_FILE, 0o600)
    _token.update(value=None, expires=0.0)


def _keys():
    data = json.loads(KEY_FILE.read_text())
    return data["client_id"], data["client_secret"]


async def _get_token(session):
    if _token["value"] and time.time() < _token["expires"]:
        return _token["value"]
    cid, secret = _keys()
    basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
    r = await session.post(TOKEN_URL, data={"grant_type": "client_credentials", "scope": SCOPE},
                           headers={"Authorization": f"Basic {basic}",
                                    "Content-Type": "application/x-www-form-urlencoded"}, timeout=15)
    if r.status_code != 200:
        raise RuntimeError(f"token eBay non concesso ({r.status_code}): controlla le chiavi")
    data = r.json()
    _token.update(value=data["access_token"], expires=time.time() + int(data.get("expires_in", 7200)) - 120)
    return _token["value"]


def _num(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def to_offer(it):
    """Un risultato eBay -> offerta nel formato dell'app. None se non rispetta le scelte (nuovo, IT/UE, euro)."""
    price = it.get("price") or {}
    if (price.get("currency") or "EUR") != "EUR":
        return None
    p = _num(price.get("value"))
    if not p:
        return None
    country = ((it.get("itemLocation") or {}).get("country") or "").upper()
    if country not in EU:
        return None
    ship = None
    opts = it.get("shippingOptions") or []
    if opts:
        cost = (opts[0].get("shippingCost") or {})
        if (cost.get("currency") or "EUR") == "EUR":
            ship = _num(cost.get("value"))
            if ship is None and opts[0].get("shippingCostType") == "FIXED":
                ship = 0.0
    seller = it.get("seller") or {}
    pct = _num(seller.get("feedbackPercentage"))
    count = seller.get("feedbackScore")
    return {
        "shop": f"eBay.it · {seller.get('username') or 'venditore'}",
        "title": it.get("title") or "",
        "price": p,
        "total": round(p + ship, 2) if ship is not None else p,
        "shipping_known": ship is not None,
        "shop_rating": round(pct / 20, 1) if pct is not None else None,
        "feedback_pct": pct,
        "shop_ratings": int(count) if isinstance(count, (int, float)) else None,
        "delivery": "" if country == "IT" else f"spedisce da {country}",
        "url": it.get("itemWebUrl") or "",
        "region": "IT" if country == "IT" else "UE",
        "via": "eBay",
        "image": ((it.get("image") or {}).get("imageUrl")),
        "condition": it.get("condition") or "",
    }


def to_abroad(it):
    """Annuncio di un venditore fuori UE: non diventa un'offerta, serve solo a spiegare perché mancano prezzi."""
    price = it.get("price") or {}
    country = ((it.get("itemLocation") or {}).get("country") or "").upper()
    p = _num(price.get("value"))
    if not p or not country or country in EU or (price.get("currency") or "EUR") != "EUR":
        return None
    ship = None
    opts = it.get("shippingOptions") or []
    if opts and ((opts[0].get("shippingCost") or {}).get("currency") or "EUR") == "EUR":
        ship = _num((opts[0].get("shippingCost") or {}).get("value"))
    return {"country": country, "title": it.get("title") or "", "total": round(p + (ship or 0), 2),
            "url": it.get("itemWebUrl") or "", "condition": it.get("condition") or ""}


async def search(q, want_used=False, timeout=12):
    """Offerte eBay.it per la ricerca. Lista vuota se eBay non è configurato o non risponde."""
    return (await search_ex(q, want_used, timeout))[0]


async def search_ex(q, want_used=False, timeout=12):
    """(offerte Italia/UE, annunci fuori UE). Gli annunci fuori UE non sono offerte: spiegano solo
    perché un prodotto non ha prezzi, quando lo vendono soltanto venditori extra UE."""
    global last_error
    if not configured():
        return [], []
    filters = ["buyingOptions:{FIXED_PRICE}", "deliveryCountry:IT", "priceCurrency:EUR"]
    if not want_used:
        filters.append("conditions:{NEW}")
    try:
        async with AsyncSession() as s:
            token = await _get_token(s)
            r = await s.get(SEARCH_URL, params={"q": q[:100], "limit": LIMIT, "filter": ",".join(filters)},
                            headers={"Authorization": f"Bearer {token}", "X-EBAY-C-MARKETPLACE-ID": "EBAY_IT",
                                     "X-EBAY-C-ENDUSERCTX": "contextualLocation=country=IT",
                                     "Accept-Language": "it-IT"}, timeout=timeout)
        if r.status_code == 401:
            _token.update(value=None, expires=0.0)
        if r.status_code != 200:
            last_error = f"risposta eBay {r.status_code}"
            return [], []
        last_error = None
        items = r.json().get("itemSummaries") or []
    except Exception as e:
        last_error = str(e)[:120]
        return [], []
    return [o for o in (to_offer(it) for it in items) if o], [a for a in (to_abroad(it) for it in items) if a]


def status():
    return {"configured": configured(), "error": last_error}


def persist_shop(shop):
    """Nel database non si salvano i nomi dei venditori eBay: resta solo 'eBay.it'."""
    return "eBay.it" if shop.startswith("eBay.it ·") else shop
