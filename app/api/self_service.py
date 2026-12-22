"""Account gestito dall'utente stesso: registrazione, password dimenticata, nuovo codice di recupero, eliminazione."""
import asyncio
import os
import time

from aiohttp import web

from .. import auth, recovery
from ..config import APP_VERSION
from .account import MIN_PASSWORD, SIGNUP_OPEN, confirm_password, logged_in, me
from .body import read_object

MAX_USERS = int(os.environ.get("MAX_UTENTI", "100"))  # ogni account fa lavorare il server: c'è un tetto
SIGNUPS_PER_HOUR = 3                                   # account nuovi dallo stesso indirizzo in un'ora
_signups: dict = {}


def _too_many_signups(ip):
    now = time.time()
    recent = [t for t in _signups.get(ip, []) if now - t < 3600]
    _signups[ip] = recent
    return len(recent) >= SIGNUPS_PER_HOUR


async def api_signup(req):
    """Nuovo account. Solo qui si dice che un nome è già preso, con lo stesso limite ai tentativi dell'accesso."""
    if not SIGNUP_OPEN:
        return web.json_response({"error": "Le registrazioni sono chiuse."}, status=403)
    ip = auth.client_ip(req)
    wait = auth.blocked(ip)
    if wait or _too_many_signups(ip):
        return web.json_response({"error": f"Troppi tentativi. Riprova tra {max(1, wait // 60) if wait else 60} minuti."}, status=429)
    body = await read_object(req)
    name = str(body.get("username") or "").strip().lower()[:64]
    pw = str(body.get("password") or "")[:200]
    if not auth.valid_name(name):
        return web.json_response({"error": "Nome utente: da 3 a 32 caratteri tra lettere minuscole, numeri, punto e trattino."}, status=400)
    if len(pw) < MIN_PASSWORD:
        return web.json_response({"error": f"La password deve avere almeno {MIN_PASSWORD} caratteri."}, status=400)
    if len(auth.list_users()) >= MAX_USERS:
        return web.json_response({"error": "Al momento non si possono creare altri account."}, status=403)
    if auth.find_user(name):
        auth.record_fail(ip)  # chi prova tanti nomi per scoprire chi c'è viene bloccato
        return web.json_response({"error": "Questo nome utente è già preso: scegline un altro."}, status=409)
    try:
        await asyncio.to_thread(auth.add_user, name, pw)
    except Exception:  # due registrazioni contemporanee con lo stesso nome
        return web.json_response({"error": "Questo nome utente è già preso: scegline un altro."}, status=409)
    _signups.setdefault(ip, []).append(time.time())
    user = auth.find_user(name)
    auth.set_notes_seen(user["id"], APP_VERSION)  # per chi arriva adesso è tutto nuovo: niente finestra delle novità
    return logged_in(req, auth.get_user(user["id"]), recovery=recovery.new_code(user["id"]))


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
