"""Stato del server, solo per l'amministratore."""
import resource

from aiohttp import web

from .. import ai, auth, db, ebay
from ..cached_search import cache_size
from ..config import CHECK_HOURS
from .account import me


async def api_health(req):
    if not me(req)["is_admin"]:
        return web.json_response({"error": "Solo per l'amministratore"}, status=403)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    return web.json_response({"ok": True, "max_ram_mb": rss, "cache": cache_size(),
                              "wishlist": db.wish_count(), "users": len(auth.list_users()),
                              "check_hours": CHECK_HOURS, "ai": await ai.status(), "ebay": ebay.status()})
