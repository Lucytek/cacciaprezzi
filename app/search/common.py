"""Costanti condivise e piccole funzioni su prezzi, testi e indirizzi."""
import re
import urllib.parse

HEADERS = {"Accept-Language": "it-IT,it;q=0.9,en;q=0.5"}
TIMEOUT = 15
EXTRA_EU = ("aliexpress.", "temu.", "shein.", "banggood.", "wish.com", "dhgate.",
            "gearbest.", "geekbuying.", "tomtop.")
EU_TLD = (".de", ".fr", ".es", ".nl", ".be", ".at", ".pt", ".ie", ".pl", ".se", ".dk",
          ".fi", ".cz", ".sk", ".si", ".hr", ".lu", ".gr", ".ro", ".bg", ".hu", ".lt",
          ".lv", ".ee", ".mt", ".cy", ".eu")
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


def clean_text(s):
    return re.sub(r"\s+", " ", str(s or "").replace("­", "").replace("​", "")).strip()


def clean_shop(s):
    s = re.sub(r"/(it|it-it)$", "", s.strip())
    return s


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
