"""Spiegazione da mostrare quando una ricerca non trova offerte."""
from .matching import is_accessory, is_used, mentions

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
