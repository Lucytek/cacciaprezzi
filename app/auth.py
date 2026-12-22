"""Account utente: password con hash scrypt, ruolo amministratore, sessioni con cookie sicuro,
blocco dopo tentativi sbagliati."""
import hashlib
import hmac
import json
import re
import secrets
import time

from . import db

LEGACY_FILE = db.DATA / "auth.json"   # vecchia password unica, convertita nell'utente "admin"
COOKIE = "cp_session"
SESSION_DAYS = 90
MAX_FAILS_IP = 5          # tentativi sbagliati per indirizzo...
WINDOW = 15 * 60          # ...in 15 minuti, poi blocco di 15 minuti
MAX_FAILS_GLOBAL = 30     # protezione extra contro attacchi da molti indirizzi
GLOBAL_WINDOW = 3600
NAME_RE = re.compile(r"^[a-z0-9._-]{3,32}$")

_c = db._db
_c.executescript("""
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt TEXT, hash TEXT,
  is_admin INTEGER DEFAULT 0, created INTEGER);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, created INTEGER, expires INTEGER, ua TEXT);
""")
if "notes_seen" not in [r["name"] for r in _c.execute("PRAGMA table_info(users)")]:
    _c.execute("ALTER TABLE users ADD COLUMN notes_seen TEXT")  # ultima versione delle note già letta
if "user_id" not in [r["name"] for r in _c.execute("PRAGMA table_info(sessions)")]:
    _c.execute("DELETE FROM sessions")  # sessioni senza utente: si rifà l'accesso
    _c.execute("ALTER TABLE sessions ADD COLUMN user_id INTEGER")
_c.commit()

_fails: dict = {}
_global_fails: list = []


def _scrypt(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)


# ---------- utenti ----------

def _migrate_legacy():
    if LEGACY_FILE.exists() and not _c.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        data = json.loads(LEGACY_FILE.read_text())
        _c.execute("INSERT INTO users(username,salt,hash,is_admin,created) VALUES('admin',?,?,1,?)",
                   (data["salt"], data["hash"], int(time.time())))
        _c.commit()
        LEGACY_FILE.rename(LEGACY_FILE.with_suffix(".json.migrato"))


_migrate_legacy()
# Dati creati prima degli account: vanno al primo amministratore.
_admin = _c.execute("SELECT id FROM users WHERE is_admin=1 ORDER BY id LIMIT 1").fetchone()
if _admin:
    _c.execute("UPDATE wishlist SET user_id=? WHERE user_id IS NULL", (_admin["id"],))
    _c.execute("UPDATE subs SET user_id=? WHERE user_id IS NULL", (_admin["id"],))
    _c.commit()


def is_configured():
    return bool(_c.execute("SELECT 1 FROM users LIMIT 1").fetchone())


def valid_name(name):
    return bool(NAME_RE.match(name or ""))


def get_user(uid):
    r = _c.execute("SELECT id,username,is_admin,notes_seen FROM users WHERE id=?", (uid,)).fetchone()
    return dict(r) if r else None


def set_notes_seen(uid, version):
    _c.execute("UPDATE users SET notes_seen=? WHERE id=?", (version, uid))
    _c.commit()


def find_user(name):
    r = _c.execute("SELECT id,username,is_admin FROM users WHERE username=?", ((name or "").lower(),)).fetchone()
    return dict(r) if r else None


def list_users():
    return [dict(r) for r in _c.execute("SELECT id,username,is_admin,created FROM users ORDER BY id")]


def add_user(name, password, admin=False):
    name = name.lower()
    if not valid_name(name):
        raise ValueError("Nome non valido: 3-32 caratteri tra lettere minuscole, numeri, punto, trattino")
    salt = secrets.token_bytes(16)
    _c.execute("INSERT INTO users(username,salt,hash,is_admin,created) VALUES(?,?,?,?,?)",
               (name, salt.hex(), _scrypt(password, salt).hex(), 1 if admin else 0, int(time.time())))
    _c.commit()


def set_password(name, password):
    u = find_user(name)
    if not u:
        raise ValueError("Utente inesistente")
    salt = secrets.token_bytes(16)
    _c.execute("UPDATE users SET salt=?, hash=? WHERE id=?", (salt.hex(), _scrypt(password, salt).hex(), u["id"]))
    _c.execute("DELETE FROM sessions WHERE user_id=?", (u["id"],))  # quell'utente rifà l'accesso ovunque
    _c.commit()


def rename_user(old, new):
    new = new.lower()
    if not valid_name(new):
        raise ValueError("Nome non valido")
    u = find_user(old)
    if not u:
        raise ValueError("Utente inesistente")
    _c.execute("UPDATE users SET username=? WHERE id=?", (new, u["id"]))
    _c.commit()


def set_admin(name, admin):
    u = find_user(name)
    if not u:
        raise ValueError("Utente inesistente")
    if not admin and u["is_admin"] and _c.execute("SELECT COUNT(*) n FROM users WHERE is_admin=1").fetchone()["n"] <= 1:
        raise ValueError("Deve restare almeno un amministratore")
    _c.execute("UPDATE users SET is_admin=? WHERE id=?", (1 if admin else 0, u["id"]))
    _c.commit()


def delete_user(name):
    u = find_user(name)
    if not u:
        raise ValueError("Utente inesistente")
    delete_user_id(u["id"])


def delete_user_id(uid):
    """Cancella l'account e tutto ciò che è suo: sessioni, lista desideri, iscrizioni alle notifiche."""
    u = get_user(uid)
    if not u:
        raise ValueError("Utente inesistente")
    if u["is_admin"] and _c.execute("SELECT COUNT(*) n FROM users WHERE is_admin=1").fetchone()["n"] <= 1:
        raise ValueError("Non puoi eliminare l'unico amministratore")
    for sql in ("DELETE FROM sessions WHERE user_id=?", "DELETE FROM wishlist WHERE user_id=?",
                "DELETE FROM subs WHERE user_id=?", "DELETE FROM users WHERE id=?"):
        _c.execute(sql, (uid,))
    _c.commit()


_DUMMY_SALT = secrets.token_bytes(16)


def check_login(name, password):
    """Restituisce l'utente se nome e password sono giusti. Stesso tempo di calcolo anche se l'utente non esiste."""
    r = _c.execute("SELECT id,salt,hash FROM users WHERE username=?", ((name or "").lower(),)).fetchone()
    if not r:
        _scrypt(password, _DUMMY_SALT)
        return None
    if hmac.compare_digest(_scrypt(password, bytes.fromhex(r["salt"])).hex(), r["hash"]):
        return get_user(r["id"])
    return None


def check_password(uid, password):
    """Conferma della password per le azioni delicate (eliminare l'account, nuovo codice di recupero)."""
    r = _c.execute("SELECT salt,hash FROM users WHERE id=?", (uid,)).fetchone()
    return bool(r) and hmac.compare_digest(_scrypt(password, bytes.fromhex(r["salt"])).hex(), r["hash"])


# ---------- sessioni ----------

def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(user_id, ua=""):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    _c.execute("INSERT INTO sessions(token_hash,created,expires,ua,user_id) VALUES(?,?,?,?,?)",
               (_hash(token), now, now + SESSION_DAYS * 86400, ua[:200], user_id))
    _c.execute("DELETE FROM sessions WHERE expires<?", (now,))
    _c.commit()
    return token


def session_user(token):
    if not token:
        return None
    r = _c.execute("SELECT user_id,expires FROM sessions WHERE token_hash=?", (_hash(token),)).fetchone()
    if not r or r["expires"] <= time.time() or r["user_id"] is None:
        return None
    return get_user(r["user_id"])


def end_session(token):
    if token:
        _c.execute("DELETE FROM sessions WHERE token_hash=?", (_hash(token),))
        _c.commit()


# ---------- blocco tentativi ----------

def blocked(ip):
    now = time.time()
    lst = [t for t in _fails.get(ip, []) if now - t < WINDOW]
    _fails[ip] = lst
    _global_fails[:] = [t for t in _global_fails if now - t < GLOBAL_WINDOW]
    if len(lst) >= MAX_FAILS_IP:
        return int(WINDOW - (now - lst[0]))
    if len(_global_fails) >= MAX_FAILS_GLOBAL:
        return int(GLOBAL_WINDOW - (now - _global_fails[0]))
    return 0


def record_fail(ip):
    now = time.time()
    _fails.setdefault(ip, []).append(now)
    _global_fails.append(now)


def clear_fails(ip):
    _fails.pop(ip, None)


def client_ip(request):
    # Dietro Tailscale Funnel/Serve l'indirizzo vero lo aggiunge il proxy in fondo a X-Forwarded-For
    # (l'ultimo valore: i precedenti potrebbero essere inventati da chi si collega).
    xff = request.headers.get("X-Forwarded-For", "")
    return xff.split(",")[-1].strip() or (request.remote or "?")
