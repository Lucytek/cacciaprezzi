"""Sceglie quali codici proporre, incrociando le fonti. Un codice è confermato se:

- hotdeals.com lo riporta usato con successo di recente, oppure
- una redazione (Topnegozi o Picodi) lo ha controllato di recente.

Le redazioni mostrano solo le ultime lettere: se hotdeals ha un codice con la stessa fine e lo stesso
sconto, lo si propone per intero.
"""
import re
from datetime import date, timedelta

from . import search

RECENT_DAYS = 14
NAMES = {"hotdeals": "hotdeals.com", "topnegozi": "Topnegozi", "picodi": "Picodi"}
# Vantaggi riservati o automatici: non sono codici che chiunque può inserire alla cassa.
_NOT_FOR_ALL = re.compile(r"compleann|student|punti|newsletter|lista n|invita|\bclub\b|partita iva|american express|"
                          r"iscriviti|iscrizione|oltre [\d.]+ codici", re.I)


def _number(text):
    m = re.search(r"\d+", text or "")
    return m.group(0) if m else None


def _same(a, b):
    """Stessa fine (maiuscole comprese) e stesso sconto."""
    return a["tail"] == b["tail"] and _number(a["discount"]) == _number(b["discount"])


def _editorial(topnegozi, picodi):
    """Offerte controllate dalle redazioni. Se ne parla una sola, la fine deve contenere una cifra:
    altrimenti può essere un segnaposto e non un codice."""
    limit = (date.today() - timedelta(days=RECENT_DAYS)).isoformat()
    groups = []
    for source, offers in (("topnegozi", topnegozi), ("picodi", picodi)):
        for o in offers:
            if _NOT_FOR_ALL.search(o["desc"]):
                continue
            twin = next((g for g in groups if source not in g["sources"] and _same(g, o)), None)
            if twin:
                twin["sources"].append(source)
                twin["checked"] = max(filter(None, (twin["checked"], o["checked"])), default=None)
                twin["expires"] = min(filter(None, (twin["expires"], o["expires"])), default=None)
            else:
                groups.append({**o, "sources": [source]})
    return [g for g in groups if g["checked"] and g["checked"] >= limit
            and (len(g["sources"]) > 1 or re.search(r"\d", g["tail"]))]


def choose(hotdeals, topnegozi, picodi):
    """(codici confermati, quanti codici di hotdeals sono stati scartati)."""
    out, matched = [], set()
    for g in _editorial(topnegozi, picodi):
        full = [c for c in hotdeals if c["code"][-3:] == g["tail"] and _number(c["discount"]) == _number(g["discount"])]
        code = full[0]["code"] if len(full) == 1 and full[0]["code"] not in matched else None
        row = {**g, "code": code, "used": 0, "saving": None, "verified": None}
        if code:
            matched.add(code)
            row["sources"] = [*g["sources"], "hotdeals"]
            if search.is_confirmed(full[0]):
                row.update({k: full[0][k] for k in ("used", "saving", "verified")})
        out.append(row)
    for c in hotdeals:
        if c["code"] not in matched and search.is_confirmed(c):
            out.append({**c, "tail": c["code"][-3:], "sources": ["hotdeals"], "checked": None, "expires": None, "url": None})
    # Prima quelli confermati da più fonti, poi quelli già interi, poi i più recenti.
    out.sort(key=lambda r: (len(r["sources"]), bool(r["code"]), max(r["checked"] or "", r["verified"] or ""), r["used"]), reverse=True)
    for r in out:
        r["sources"] = [NAMES[s] for s in r["sources"]]
    used = sum(1 for r in out if r["code"])
    return out, len(hotdeals) - used
