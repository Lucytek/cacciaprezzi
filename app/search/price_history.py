"""Storico passato: prezzi di Amazon.it pubblicati da tracciaprezzo.it.

Le pagine prodotto /p/ del sito sono pubbliche e consentite dal suo robots.txt (la ricerca
interna no): la pagina si trova con un motore di ricerca, una volta sola per prodotto.
"""
import json
import re
import time

from .common import clean_text, domain
from .matching import same_product
from .web import ddg_paused, fetcher, new_session, web_search_ex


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
    return None, reached_any and not ddg_paused()


async def amazon_history(url):
    async with new_session() as session:
        html = await fetcher.get(session, url)
    if not html:
        return None
    t = re.search(r"<title>([^<]+)</title>", html)
    return {"url": url, "title": clean_text(t.group(1)) if t else "", "points": parse_tracciaprezzo(html)}
