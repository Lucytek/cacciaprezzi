"""Lettura dei dati inviati dall'app."""
import json

from aiohttp import web


async def read_object(req):
    """Il corpo JSON della richiesta come dizionario. Se non è valido risponde 400 invece di un errore del server."""
    try:
        body = await req.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text=json.dumps({"error": "Dati non validi"}), content_type="application/json")
    return body
