"""Pertinenza: capire se un titolo parla davvero del prodotto cercato."""
import re
import urllib.parse

from .common import clean_text

VARIANTS = {"plus", "pro", "max", "mini", "ultra", "lite", "fe", "neo", "slim", "xl", "super", "ti"}
STOP = {"con", "per", "della", "delle", "dello", "the", "and", "and", "nuovo", "nuova", "originale"}
UNIT_WORDS = {"tazze", "tazza", "cups", "cup", "pezzi", "pz", "pcs", "pack"}
ACCESSORY = re.compile(
    r"unit[aà] disco|disc drive|custodi[ae]|\bcover\b|\bcavo\b|caricator|pellicol|vetro temperato|"
    r"\bsupporto\b|ricambi|adattator|\bskin\b|\bborsa\b|adesiv|stazione di ricarica|base di ricarica|"
    r"\bstand\b|staffa|telecomando|compatibile con|\bper (?:ps5|ps4|iphone|ipad|samsung|playstation|xbox|switch|macbook)\b|"
    r"\bdissipatore\b|\bheatsink\b|\bcase esterno\b|\benclosure\b|\bcartuccia\b|\bfiltro\b|\bguarnizion|"
    # Teche, vetrine, istruzioni sciolte e kit luci per set da collezione (LEGO e simili)
    r"\bteca\b|vetrin|display case|showcase|plexiglas|espositor|solo (?:le )?istruzioni|instructions only|only instructions|"
    r"kit (?:di )?luci|kit (?:di )?illuminazione|light(?:ing)? kit|led kit|\bper (?:il )?(?:set )?lego\b|\bmoc\b", re.I)
USED = re.compile(r"ricondizionat|usat[oa]|refurbish|reconditioned|seconda mano|second hand|grado [abc]\b|outlet usato", re.I)
_cap = re.compile(r"\b(\d+(?:[.,]\d+)?)(tb|gb)\b")
_code_re = re.compile(r"\b[A-Za-z0-9][A-Za-z0-9-]{5,24}\b")


def _norm(s):
    s = clean_text(s).lower()
    s = re.sub(r"(\d)\s+(tb|gb|mb|mah|w|hz|mm|cm|kg|g|ml|l|pollici|\")\b", r"\1\2", s)
    return s


def tokens(s):
    return [t for t in re.split(r"[^a-z0-9àèéìòù+]+", _norm(s)) if t]


def query_key(q):
    return " ".join(sorted(set(tokens(q))))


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


def extra_words(query, name):
    """Quante parole ha il nome in più rispetto alla ricerca: a parità di pertinenza si preferisce
    il modello base ("Moka Express 3") alle edizioni speciali ("Moka Express Stranger Things 3 tazze")."""
    # Contano solo le parole senza cifre (nomi di edizione, colori): "2280" o "MZ-V9V2T0BW" sono dati tecnici.
    qt = set(tokens(query))
    return sum(1 for t in tokens(name)
               if t not in qt and t not in STOP and t not in UNIT_WORDS and not re.search(r"\d", t))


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


def same_product(q, text):
    """Abbinamento severo per lo storico: devono esserci TUTTE le parole significative
    (marca compresa), non solo la maggior parte. Evita che "Monster energy drink" diventi "Red Bull energy drink"."""
    if not relevant(q, text):
        return False
    tt = set(tokens(text))
    joined = "".join(tokens(text))
    words = [t for t in tokens(q) if len(t) > 2 and t not in STOP and not re.search(r"\d", t)]
    return all(t in tt or t in joined for t in words)


def _caps(s):
    return {m.group(1).replace(",", ".") + m.group(2) for m in _cap.finditer(_norm(s))}


def _caps_in_gb(s):
    """Le capacità del testo in GB, così 2TB, 2000GB e 2048GB risultano uguali."""
    out = set()
    for cap in _caps(s):
        size = float(cap[:-2])
        if cap.endswith("tb"):
            size *= 1000
        elif size >= 1000 and size % 1024 == 0:
            size = size / 1024 * 1000
        out.add(size)
    return out


def capacity_conflict(q, name, hint):
    """True se il nome della pagina dichiara una capacità che non c'è né nella ricerca né nel testo di aiuto.
    Esempio: indirizzo "ssd-crucial-2-tb-p310" ma prodotto in vendita "Crucial P310 da 500 GB"."""
    wanted, sold = _caps_in_gb(q), _caps_in_gb(name)
    return bool(wanted and sold) and not sold & (wanted | _caps_in_gb(hint))


def is_accessory(q, title):
    m = ACCESSORY.search(title or "")
    return bool(m) and not ACCESSORY.search(q)


def is_used(text):
    return bool(USED.search(text or ""))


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


def page_hint(q, name, url, result_title):
    """Se il nome della pagina non basta a riconoscere il prodotto (manca il codice o il modello)
    ma il titolo del risultato di ricerca o l'indirizzo lo contengono, restituisce quel testo da affiancare
    al nome. Esempio: lego.com chiama il set 75457 solo "Super Star Destroyer Executor"."""
    if relevant(q, name):
        return ""

    def helps(text):
        return text and relevant(q, text) and not is_accessory(q, text) and not capacity_conflict(q, name, text)

    if helps(result_title):
        return result_title[:120]
    slug = urllib.parse.urlparse(url).path.rsplit("/", 1)[-1]
    slug = re.sub(r"\.(html?|php|aspx)$", "", slug).replace("-", " ").replace("_", " ")
    if helps(slug):
        return slug[:120]
    return ""
