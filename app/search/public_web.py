"""Apertura delle pagine esterne: solo siti pubblici, anche dopo un rinvio.

Gli indirizzi arrivano dai motori di ricerca e dai siti stessi. Senza questo controllo una pagina potrebbe rimandare
il server verso se stesso, il router o gli altri dispositivi di casa.
"""
import asyncio
import ipaddress
import re
import time
import urllib.parse

from curl_cffi import CurlOpt

MAX_REDIRECTS = 10
PORTS = {"http": 80, "https": 443}


class NotPublic(Exception):
    """L'indirizzo non è quello di un sito pubblico."""


def _is_public(ip):
    addr = ipaddress.ip_address(ip.split("%")[0])
    addr = getattr(addr, "ipv4_mapped", None) or addr
    return addr.is_global and not addr.is_multicast


def _split(url):
    """(indirizzo riscritto in modo non ambiguo, sito, porta). Niente nome utente o caratteri che due programmi
    potrebbero leggere in modo diverso."""
    if re.search(r"[\\\x00-\x20]", url):
        raise NotPublic(url)
    try:
        u = urllib.parse.urlsplit(url)
        host = (u.hostname or "").encode("idna").decode()
        port = u.port or PORTS[u.scheme]
    except (ValueError, KeyError) as e:
        raise NotPublic(url) from e
    if u.scheme not in PORTS or not host or "@" in u.netloc or ":" in host:
        raise NotPublic(url)
    netloc = host if port == PORTS[u.scheme] else f"{host}:{port}"
    return urllib.parse.urlunsplit((u.scheme, netloc, u.path, u.query, "")), host, port


async def _pin(session, host, port):
    """Controlla dove porta il nome e lo fissa per tutta la sessione: chi gestisce il sito non può cambiarlo
    tra il controllo e la richiesta."""
    pins = session.curl_options.setdefault(CurlOpt.RESOLVE, [])
    prefix = f"{host}:{port}:"
    if any(p.startswith(prefix) for p in pins):
        return
    found = await asyncio.get_running_loop().getaddrinfo(host, port, proto=6)  # 6 = TCP
    ips = list(dict.fromkeys(info[4][0] for info in found))
    if not ips or not all(_is_public(ip) for ip in ips):
        raise NotPublic(host)
    pins.append(prefix + ",".join(f"[{ip}]" if ":" in ip else ip for ip in ips))


async def get(session, url, timeout, **kw):
    """Come session.get, ma ogni passaggio (anche i rinvii) deve portare a un sito pubblico."""
    deadline = time.monotonic() + timeout

    def left():
        return max(0.1, deadline - time.monotonic())

    for _ in range(MAX_REDIRECTS + 1):
        url, host, port = _split(url)
        async with asyncio.timeout(left()):
            await _pin(session, host, port)
        r = await session.get(url, timeout=left(), allow_redirects=False, **kw)
        target = r.headers.get("location")
        if r.status_code not in (301, 302, 303, 307, 308) or not target:
            return r
        url = urllib.parse.urljoin(url, target.strip().replace(" ", "%20"))
    raise NotPublic("troppi rinvii")
