"""Accesso: login, uscita, note di aggiornamento e protezione delle API."""
import asyncio
import json
import os

from aiohttp import web

from .. import auth, recovery
from ..config import APP_VERSION, PHONE_API

PUBLIC_API = {"/api/login", "/api/auth", "/api/recover", "/api/signup"}
MIN_PASSWORD = 10
SIGNUP_OPEN = os.environ.get("REGISTRAZIONE", "aperta") == "aperta"


def me(req):
    return req["user"]


async def api_auth(req):
    u = auth.session_user(req.cookies.get(auth.COOKIE))
    return web.json_response({"logged": bool(u), "configured": auth.is_configured(), "signup": SIGNUP_OPEN,
                              "username": u["username"] if u else None,
                              "is_admin": bool(u and u["is_admin"]),
                              "version": APP_VERSION,
                              "has_recovery": bool(u) and recovery.has_code(u["id"]),
                              "show_notes": bool(u) and u.get("notes_seen") != APP_VERSION})


async def api_notes_seen(req):
    """Le note di aggiornamento si mostrano una sola volta per utente (su qualsiasi dispositivo)."""
    auth.set_notes_seen(me(req)["id"], APP_VERSION)
    return web.json_response({"ok": True})


async def api_login(req):
    ip = auth.client_ip(req)
    wait = auth.blocked(ip)
    if wait:
        return web.json_response({"error": f"Troppi tentativi. Riprova tra {max(1, wait // 60)} minuti."}, status=429)
    if not auth.is_configured():
        return web.json_response({"error": "Nessun account creato sul server."}, status=503)
    try:
        body = await req.json()
    except Exception:
        body = {}
    name = str(body.get("username") or "").strip()[:64]
    pw = str(body.get("password") or "")[:200]
    user = await asyncio.to_thread(auth.check_login, name, pw)
    if not user:
        auth.record_fail(ip)
        await asyncio.sleep(1)  # rallenta i tentativi automatici
        return web.json_response({"error": "Nome utente o password errati."}, status=401)
    auth.clear_fails(ip)
    return logged_in(req, user)


def logged_in(req, user, **extra):
    """Risposta di accesso riuscito: apre una sessione e la salva nel cookie."""
    token = auth.new_session(user["id"], req.headers.get("User-Agent", ""))
    resp = web.json_response({"ok": True, "username": user["username"], "is_admin": bool(user["is_admin"]),
                              "version": APP_VERSION, "has_recovery": recovery.has_code(user["id"]),
                              "show_notes": user.get("notes_seen") != APP_VERSION, **extra})
    resp.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_DAYS * 86400, httponly=True,
                    secure=True, samesite="Strict", path="/")
    return resp


async def confirm_password(req, password):
    """Errore 403 se la password non è quella dell'utente collegato. Conta come tentativo sbagliato,
    così chi trova un telefono già collegato non può provare password all'infinito."""
    ip = auth.client_ip(req)
    wait = auth.blocked(ip)
    if wait:
        raise web.HTTPTooManyRequests(text=_err(f"Troppi tentativi. Riprova tra {max(1, wait // 60)} minuti."),
                                      content_type="application/json")
    if not await asyncio.to_thread(auth.check_password, me(req)["id"], str(password or "")[:200]):
        auth.record_fail(ip)
        await asyncio.sleep(1)
        raise web.HTTPForbidden(text=_err("Password errata.", "badpwd"), content_type="application/json")
    auth.clear_fails(ip)


def _err(msg, code=None):
    return json.dumps({"error": msg, "code": code} if code else {"error": msg})


async def api_logout(req):
    auth.end_session(req.cookies.get(auth.COOKIE))
    resp = web.json_response({"ok": True})
    resp.del_cookie(auth.COOKIE, path="/")
    return resp


@web.middleware
async def auth_mw(req, handler):
    if req.path.startswith("/api/") and req.path not in PUBLIC_API and not req.path.startswith(PHONE_API):
        user = auth.session_user(req.cookies.get(auth.COOKIE))
        if not user:
            return web.json_response({"error": "Accesso richiesto", "login": True}, status=401)
        if req.method not in ("GET", "HEAD") and req.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return web.json_response({"error": "Richiesta non consentita"}, status=403)
        req["user"] = user
    return await handler(req)
