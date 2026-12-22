"""Pagine dei negozi affidate all'app iPhone. L'app le rimanda per ricontrollare un prezzo: la firma prova che
le ha scelte il server, così nessuno può fargli aprire un indirizzo qualsiasi."""
import hashlib
import hmac
import secrets

from . import db

MAX_URLS = 14
_key = None


def _secret():
    global _key
    if _key is None:
        saved = db.meta_get("url_key") or secrets.token_hex(32)
        db.meta_set("url_key", saved)
        _key = saved.encode()
    return _key


def _sign(url):
    return hmac.new(_secret(), url.encode(), hashlib.sha256).hexdigest()[:32]


def sign(urls):
    return [{"url": u, "sig": _sign(u)} for u in urls[:MAX_URLS]]


def verified(items):
    """Solo gli indirizzi con la firma giusta."""
    out = []
    for it in (items if isinstance(items, list) else [])[:MAX_URLS]:
        url, sig = (it.get("url"), it.get("sig")) if isinstance(it, dict) else (None, None)
        if isinstance(url, str) and isinstance(sig, str) and hmac.compare_digest(_sign(url).encode(), sig.encode()):
            out.append(url)
    return list(dict.fromkeys(out))
