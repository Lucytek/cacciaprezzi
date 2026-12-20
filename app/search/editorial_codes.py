"""Lettura di Topnegozi e Picodi: codici controllati a mano da una redazione.

Le pagine mostrano solo le ultime lettere del codice (es. "…E15"); quello intero compare sul sito
dopo un tocco. Le pagine che lo svelano sono vietate ai programmi, quindi qui non si leggono:
l'app apre l'offerta e il codice lo prende l'utente.
"""
import re
from datetime import date

from selectolax.lexbor import LexborHTMLParser as HTML

from .common import clean_text

TOPNEGOZI = "https://www.topnegozi.it"
PICODI = "https://www.picodi.com"


def _iso(text):
    """'17/12/2026' o '19/12/26' -> '2026-12-17'. None se non c'è una data."""
    m = re.search(r"(\d{2})/(\d{2})/(\d{4}|\d{2})\b", text or "")
    if not m:
        return None
    day, month, year = m.groups()
    return f"{year if len(year) == 4 else '20' + year}-{month}-{day}"


def _text(node, css):
    found = node.css_first(css)
    return clean_text(found.text()) if found else ""


def _offer(tail, title, checked, expires, url):
    amount = re.search(r"\d+(?:[.,]\d+)?\s?[%€]|€\s?\d+", title)
    return {"tail": tail, "discount": amount.group(0).replace(" ", "") if amount else "", "desc": title,
            "checked": checked, "expires": expires, "url": url}


def _valid(offer):
    """Scarta scaduti e segnaposto: nelle offerte senza codice vero la fine non è fatta di lettere e cifre."""
    return bool(re.fullmatch(r"[A-Za-z0-9]{3}", offer["tail"])) and \
        (not offer["expires"] or offer["expires"] >= date.today().isoformat())


def parse_topnegozi(html, slug):
    out = []
    for o in HTML(html).css("div.offer-wrap.coupon-code"):
        expires = re.search(r"Scade il (\S+)", o.text())
        out.append(_offer(_text(o, ".voucher-code"), _text(o, "h3"), _iso(_text(o, ".coupon-verified")),
                          _iso(expires.group(1)) if expires else None,
                          f"{TOPNEGOZI}/{slug}#o{o.attributes.get('data-offerid')}"))
    return [o for o in out if _valid(o)]


def parse_picodi(html, slug):
    updated = re.search(r"Ultimo aggiornamento.{0,400}?(\d{2}/\d{2}/\d{2})\b", html, re.S)
    checked = _iso(updated.group(1)) if updated else None
    out = []
    for o in HTML(html).css("li.of.type-code"):
        if "of--archived" in (o.attributes.get("class") or ""):
            continue
        tail = re.search(r"Scopri il codice\s*(\S*?)\s*Scade", _text(o, ".of__btn-container"))
        expires = (o.attributes.get("data-c") or "")[:10].replace("/", "-")
        title = re.sub(r"\s*\|?\s*codice (?:sconto|promozionale)\s+[^|]*$", "", _text(o, ".of__title"), flags=re.I)
        out.append(_offer(tail.group(1) if tail else "", title, checked,
                          expires if expires and not expires.startswith("2099") else None,
                          f"{PICODI}/it/{slug}#cid={o.attributes.get('data-offer-id')}"))
    return [o for o in out if _valid(o)]
