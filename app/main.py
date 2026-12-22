"""Server web dell'app: indirizzi delle API e file dell'interfaccia. Un solo processo, pochi MB."""
import logging

from aiohttp import web

from . import push
from .api import account, health, imports, lookup, notifications, phone, self_service, wishlist
from .config import HOST, PORT, STATIC
from .scheduler import scheduler


@web.middleware
async def headers_mw(req, handler):
    resp = await handler(req)
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    p = req.path
    if p.startswith("/api/") or p in ("/", "/index.html", "/sw.js", "/privacy", "/privacy.html", "/privacy-iphone", "/privacy-iphone.html"):
        resp.headers["Cache-Control"] = "no-cache"
    else:
        resp.headers["Cache-Control"] = "public, max-age=86400"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


async def index(req):
    return web.FileResponse(STATIC / "index.html")


async def privacy(req):
    return web.FileResponse(STATIC / "privacy.html")


async def privacy_iphone(req):
    return web.FileResponse(STATIC / "privacy-iphone.html")


async def sw(req):
    return web.FileResponse(STATIC / "sw.js", headers={"Service-Worker-Allowed": "/"})


def make_app():
    app = web.Application(middlewares=[headers_mw, phone.phone_mw, account.auth_mw], client_max_size=64 * 1024)
    app.add_routes([
        web.get("/api/auth", account.api_auth),
        web.post("/api/login", account.api_login),
        web.post("/api/logout", account.api_logout),
        web.post("/api/notes/seen", account.api_notes_seen),
        web.post("/api/signup", self_service.api_signup),
        web.post("/api/recover", self_service.api_recover),
        web.post("/api/account/recovery", self_service.api_new_recovery),
        web.post("/api/account/delete", self_service.api_delete_account),
        web.get("/privacy", privacy),
        web.get("/privacy-iphone", privacy_iphone),
        web.get("/api/search", lookup.api_search),
        web.get("/api/coupons", lookup.api_coupons),
        web.get("/api/codes", lookup.api_codes),
        web.get("/api/codes/shops", lookup.api_code_shops),
        web.get("/api/wishlist", wishlist.api_wish_list),
        web.get("/api/wishlist/export", wishlist.api_wish_export),
        web.post("/api/wishlist", wishlist.api_wish_add),
        web.patch("/api/wishlist/{id:\\d+}", wishlist.api_wish_patch),
        web.delete("/api/wishlist/{id:\\d+}", wishlist.api_wish_delete),
        web.post("/api/wishlist/{id:\\d+}/check", wishlist.api_wish_check),
        web.get("/api/wishlist/{id:\\d+}/history", wishlist.api_wish_history),
        web.post("/api/import/parse", imports.api_import_parse),
        web.post("/api/import/add", imports.api_import_add),
        web.get("/api/push/key", notifications.api_push_key),
        web.post("/api/push/subscribe", notifications.api_push_sub),
        web.post("/api/push/test", notifications.api_push_test),
        web.get("/api/health", health.api_health),
        *phone.ROUTES,
        web.get("/", index),
        web.get("/sw.js", sw),
    ])
    app.router.add_static("/", STATIC, show_index=False)
    app.cleanup_ctx.append(scheduler)
    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    push.public_key()
    web.run_app(make_app(), host=HOST, port=PORT, access_log=None, print=None)
