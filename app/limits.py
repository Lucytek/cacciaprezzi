"""Limiti per l'app iPhone, che usa il server senza account: per indirizzo e in totale.

CORS non ferma chi chiama il server da un programma: senza un tetto chiunque potrebbe farci leggere
centinaia di pagine, e i siti dei negozi bloccherebbero anche gli altri utenti.
"""
import asyncio
import ipaddress
import os
import time

HOUR = 3600
_factor = float(os.environ.get("LIMITI_IPHONE", "1"))  # 0.5 = metà, 2 = doppio


def _n(value):
    return max(1, int(value * _factor))


# tipo di richiesta -> (massimo all'ora per indirizzo, massimo all'ora in totale)
LIMITS = {
    "richieste": (_n(600), _n(6000)),   # tutte, anche quelle con la risposta già pronta
    "ricerche": (_n(60), _n(300)),      # quelle che fanno leggere pagine dei negozi
    "codici": (_n(30), _n(90)),         # negozi da rileggere sui siti di codici, i più severi
}
MAX_TRACKED = 5000
slots = asyncio.Semaphore(3)            # ricerche dell'app iPhone insieme: il resto del server resta libero

_hits: dict = {}                        # (tipo, indirizzo) -> orari dell'ultima ora, solo in memoria


class TooMany(Exception):
    def __init__(self, wait, everyone):
        minutes = max(1, round(wait / 60))
        when = f"Riprova tra {minutes} {'minuto' if minutes == 1 else 'minuti'}."
        super().__init__(("In questo momento il servizio è molto usato. " if everyone
                          else "Hai fatto molte ricerche in poco tempo. ") + when)
        self.wait = max(1, int(wait))


def source_of(ip):
    """Con IPv6 un solo telefono ha miliardi di indirizzi: si conta la sua rete."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip[:64]
    return str(ipaddress.ip_network(f"{ip}/64", strict=False)) if addr.version == 6 else ip


def _recent(key, now):
    recent = [t for t in _hits.get(key, ()) if now - t < HOUR]
    if recent:
        _hits[key] = recent
    else:
        _hits.pop(key, None)
    return recent


def spend(kind, ip):
    """Conta una richiesta. TooMany se l'indirizzo o tutti insieme hanno superato il limite."""
    now = time.time()
    if len(_hits) > MAX_TRACKED:
        for key in list(_hits):
            _recent(key, now)
    keys = ((kind, source_of(ip)), (kind, "*"))
    for key, limit in zip(keys, LIMITS[kind]):
        recent = _recent(key, now)
        if len(recent) >= limit:
            raise TooMany(HOUR - (now - recent[0]), everyone=key[1] == "*")
    for key in keys:
        _hits.setdefault(key, []).append(now)


def allowed(kind, ip):
    try:
        spend(kind, ip)
        return True
    except TooMany:
        return False
