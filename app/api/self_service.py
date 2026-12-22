"""Account gestito dall'utente stesso: password dimenticata, nuovo codice di recupero, eliminazione."""
import asyncio

from aiohttp import web

from .. import auth, recovery
from .account import MIN_PASSWORD, confirm_password, logged_in, me
from .body import read_object


async def api_recover(req):
    """Nuova password con il codice di recupero. Non dice mai se il nome utente esiste."""
    ip = auth.client_ip(req)
    wait = auth.blocked(ip)
    if wait:
        return web.json_response({"error": f"Troppi tentativi. Riprova tra {max(1, wait // 60)} minuti."}, status=429)
    body = await read_object(req)
    name = str(body.get("username") or "").strip()[:64]
    code = str(body.get("code") or "")[:64]
    pw = str(body.get("password") or "")[:200]
    if len(pw) < MIN_PASSWORD:
        return web.json_response({"error": f"La nuova password deve avere almeno {MIN_PASSWORD} caratteri."}, status=400)
    user = await asyncio.to_thread(recovery.recover, name, code, pw)
    if not user:
        auth.record_fail(ip)
        await asyncio.sleep(1)  # rallenta i tentativi automatici
        return web.json_response({"error": "Nome utente o codice errati."}, status=403)
    auth.clear_fails(ip)
    # Il codice usato non vale più: se ne crea subito uno nuovo, da salvare.
    return logged_in(req, user, recovery=recovery.new_code(user["id"]))


async def api_new_recovery(req):
    body = await read_object(req)
    await confirm_password(req, body.get("password"))
    return web.json_response({"recovery": recovery.new_code(me(req)["id"])})


async def api_delete_account(req):
    """Eliminazione definitiva, con conferma della password."""
    body = await read_object(req)
    await confirm_password(req, body.get("password"))
    try:
        auth.delete_user_id(me(req)["id"])
    except ValueError as e:
        return web.json_response({"error": str(e)}, status=409)
    resp = web.json_response({"ok": True})
    resp.del_cookie(auth.COOKIE, path="/")
    return resp
