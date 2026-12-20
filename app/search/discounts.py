"""Codici sconto dei negozi: hotdeals.com, con la ricerca web come riserva."""
import asyncio
import re
import urllib.parse

from selectolax.lexbor import LexborHTMLParser as HTML

from .common import HEADERS, TIMEOUT, clean_shop, clean_text, domain
from .web import new_session, web_search_ex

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
