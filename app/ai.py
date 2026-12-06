"""Controllo con l'AI locale (Ollama): l'offerta è davvero il prodotto cercato?

Usata solo sulle offerte dubbie, cioè quelle che le regole normali tengono ma senza certezza.
Tutto resta sul server. Se l'AI non risponde in tempo, valgono le regole normali.
"""
import asyncio
import hashlib
import json
import os
import time

from curl_cffi.requests import AsyncSession

from . import db

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = os.environ.get("AI_MODEL", "gemma4:e4b-it-qat")
ENABLED = os.environ.get("AI_ENABLED", "1") == "1"
MAX_ITEMS = 25          # titoli per richiesta
KEEP_ALIVE = "15m"      # il modello resta caricato: evita i ~7 s di avvio a ogni ricerca

_lock = asyncio.Lock()  # Ollama lavora una richiesta alla volta: niente code inutili da parte nostra

db._db.execute("""CREATE TABLE IF NOT EXISTS ai_cache(
  qkey TEXT, th TEXT, same INTEGER, ts INTEGER, PRIMARY KEY(qkey, th))""")
db._db.commit()

PROMPT = """Sei un controllore di prodotti per un comparatore di prezzi italiano.
Prodotto cercato: "{q}"

Per ogni titolo di offerta qui sotto, decidi se è ESATTAMENTE lo stesso prodotto cercato.
Considera uguale: stesso marchio, stesso modello e stessa variante (es. Pro/Plus/Super/Ti), stessa capacità o taglia.
Differenze ammesse: colore, codice negozio, parole di marketing, confezione standard.
NON è lo stesso prodotto: marca diversa, modello o generazione diversa, variante diversa, capacità diversa,
accessori o ricambi per quel prodotto, kit o bundle con più pezzi diversi da quelli cercati, usato o ricondizionato.

{codes}Titoli:
{items}

Rispondi solo con il JSON richiesto: in "uguali" i numeri dei titoli che sono lo stesso prodotto."""

SCHEMA = {"type": "object", "properties": {"uguali": {"type": "array", "items": {"type": "integer"}}},
          "required": ["uguali"]}


def _th(title):
    return hashlib.sha1(title.strip().lower().encode()).hexdigest()[:16]


def _cached(qkey, titles):
    out = {}
    for t in titles:
        r = db._db.execute("SELECT same FROM ai_cache WHERE qkey=? AND th=?", (qkey, _th(t))).fetchone()
        if r is not None:
            out[t] = bool(r["same"])
    return out


def _store(qkey, verdicts):
    now = int(time.time())
    db._db.executemany("INSERT OR REPLACE INTO ai_cache VALUES(?,?,?,?)",
                       [(qkey, _th(t), 1 if v else 0, now) for t, v in verdicts.items()])
    db._db.commit()


async def _ask(q, titles, timeout, known_codes=()):
    items = "\n".join(f"{i + 1}. {t[:140]}" for i, t in enumerate(titles))
    codes = (f"Codici produttore noti di questo prodotto: {', '.join(known_codes)}. "
             "Un titolo che contiene uno di questi codici è lo stesso prodotto.\n\n") if known_codes else ""
    body = {"model": MODEL, "prompt": PROMPT.format(q=q, items=items, codes=codes), "stream": False, "think": False,
            "format": SCHEMA, "keep_alive": KEEP_ALIVE,
            "options": {"temperature": 0, "num_predict": 200}}
    async with AsyncSession() as s:
        r = await s.post(f"{OLLAMA_URL}/api/generate", json=body, timeout=timeout)
    if r.status_code != 200:
        raise RuntimeError(f"Ollama {r.status_code}")
    data = json.loads(r.json().get("response") or "{}")
    same = {int(i) for i in data.get("uguali", []) if str(i).lstrip("-").isdigit()}
    return {t: (i + 1) in same for i, t in enumerate(titles)}


async def status():
    """Per la sezione Server: l'AI è raggiungibile e il modello è installato?"""
    if not ENABLED:
        return {"enabled": False, "model": MODEL, "ok": False}
    try:
        async with AsyncSession() as s:
            r = await s.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        names = [m.get("name") for m in r.json().get("models", [])]
        return {"enabled": True, "model": MODEL, "ok": MODEL in names}
    except Exception:
        return {"enabled": True, "model": MODEL, "ok": False}


async def verify(q, qkey, titles, timeout=15.0, known_codes=()):
    """Restituisce (verdetti {titolo: True/False}, stato).
    stato: 'ok', 'cache', 'spento', 'occupato', 'non_disponibile'. In caso di problemi i verdetti mancano
    e chi chiama tiene il risultato delle regole normali."""
    titles = list(dict.fromkeys(t for t in titles if t and t.strip()))
    if not titles:
        return {}, "ok"
    if not ENABLED:
        return {}, "spento"
    verdicts = _cached(qkey, titles)
    todo = [t for t in titles if t not in verdicts][:MAX_ITEMS]
    if not todo:
        return verdicts, "cache"
    deadline = time.monotonic() + timeout
    try:
        # Se l'AI è già impegnata (un'altra ricerca o un altro servizio) aspettiamo solo entro il tempo massimo.
        await asyncio.wait_for(_lock.acquire(), timeout=max(0.1, deadline - time.monotonic()))
    except asyncio.TimeoutError:
        return verdicts, "occupato"
    try:
        new = await asyncio.wait_for(_ask(q, todo, timeout, known_codes), timeout=max(1.0, deadline - time.monotonic()))
    except Exception:
        return verdicts, "non_disponibile"
    finally:
        _lock.release()
    _store(qkey, new)
    verdicts.update(new)
    return verdicts, "ok"
