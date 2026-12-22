"""Iscrizione alle notifiche push e notifica di prova."""
from aiohttp import web

from .. import db, push
from .account import me
from .body import read_object


async def api_push_key(req):
    return web.json_response({"key": push.public_key()})


async def api_push_sub(req):
    sub = await read_object(req)
    if not push.is_push_service(sub.get("endpoint")):
        return web.json_response({"error": "Iscrizione non valida"}, status=400)
    db.sub_add(sub, me(req)["id"])
    return web.json_response({"ok": True})


async def api_push_test(req):
    n = await push.send(me(req)["id"], "Notifiche attive",
                        "Riceverai un avviso quando un prodotto della lista scende di prezzo.", "/#lista")
    return web.json_response({"sent": n})
