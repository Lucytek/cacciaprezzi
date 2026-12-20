"""Lettura dei codici sconto da hotdeals.com e scelta di quelli confermati dall'uso."""
import re
from datetime import date, timedelta

from selectolax.lexbor import LexborHTMLParser as HTML

from .common import clean_text

HOTDEALS = "https://it.hotdeals.com"
CONFIRMED_DAYS = 14  # un codice usato con successo prima di così può essere già finito


def _saving(attrs):
    """Risparmio medio in euro registrato dalla fonte, se c'è."""
    value = attrs.get("data-avg-saving-amount")
    if not value or attrs.get("data-recent-saving-currency") != "EUR":
        return None
    try:
        return float(value.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _describe(text):
    """(sconto, descrizione) dal testo del riquadro: '-20% CODICE Verificato Sconto del 20% su… Usato 8 volte'."""
    head = text.split("CODICE", 1)
    discount = head[0].strip()[:20] if len(head) > 1 else ""
    desc = head[1].strip() if len(head) > 1 else text
    desc = re.sub(r"^Verificato\s*(?:· Vedi verifica\s*)?", "", desc)
    desc = re.split(r"\s(?:Usato \d|Verificato|Scopri il codice|Vedi dettagli)", desc, maxsplit=1)[0].strip()
    if len(desc) > 80:
        desc = desc[:80].rsplit(" ", 1)[0] + "…"
    return discount, desc


def parse_hotdeals(html, slug):
    """Tutti i codici non scaduti dalla pagina del negozio, dal più recente e più usato."""
    out, seen = [], set()
    want, today = slug.replace("-", ""), date.today().isoformat()
    for c in HTML(html).css("[data-code]"):
        a = c.attributes
        code = (a.get("data-code") or "").strip()
        merchant = re.sub(r"[.\-]", "", (a.get("data-merchant") or "").lower())
        # La pagina può mostrare anche codici di altri negozi (box "simili"): teniamo solo quelli del negozio.
        if not code or code in seen or (merchant and want not in merchant):
            continue
        text = clean_text(c.text())
        expires = (a.get("data-expiration-date") or "")[:10]
        if re.search(r"\bscadut", text, re.I) or (expires and expires < today):
            continue
        seen.add(code)
        discount, desc = _describe(text)
        used = a.get("data-used-times") or ""
        out.append({"code": code, "discount": discount, "desc": desc, "saving": _saving(a),
                    "used": int(used) if used.isdigit() else 0,
                    "verified": (a.get("data-recent-saving-on") or "")[:10] or None, "source": "hotdeals.com"})
    out.sort(key=lambda x: (x["verified"] or "", x["used"]), reverse=True)
    return out


def is_confirmed(code):
    """Vero se qualcuno lo ha usato di recente e ha davvero risparmiato. La sola data non basta:
    la fonte la aggiorna anche su codici che nessuno risulta aver usato."""
    limit = (date.today() - timedelta(days=CONFIRMED_DAYS)).isoformat()
    return bool(code["verified"] and code["verified"] >= limit and code["used"] > 0 and code["saving"])
