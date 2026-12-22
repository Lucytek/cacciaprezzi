"""Password dimenticata: ogni account può avere un codice di recupero, mostrato una volta sola
e valido per un solo cambio di password. Così non serve chiedere un'email.
Nel database resta solo l'impronta del codice, mai il codice stesso."""
import hashlib
import hmac
import secrets

from . import auth, db

LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"   # senza I, L, O, U: si confondono con altri caratteri
LENGTH = 16                                     # 80 bit: impossibile da indovinare

_c = db._db
if "recovery" not in [r["name"] for r in _c.execute("PRAGMA table_info(users)")]:
    _c.execute("ALTER TABLE users ADD COLUMN recovery TEXT")
    _c.commit()


def _clean(code):
    """Chi ricopia a mano può scrivere minuscole, spazi o lettere simili ai numeri."""
    c = str(code or "").upper().replace("O", "0").replace("I", "1").replace("L", "1")
    return "".join(ch for ch in c if ch in LETTERS)


def _print(code):
    return hashlib.sha256(code.encode()).hexdigest()


def new_code(user_id):
    """Crea un codice nuovo (il precedente smette di valere) e lo restituisce a gruppi di quattro."""
    code = "".join(secrets.choice(LETTERS) for _ in range(LENGTH))
    _c.execute("UPDATE users SET recovery=? WHERE id=?", (_print(code), user_id))
    _c.commit()
    return "-".join(code[i:i + 4] for i in range(0, LENGTH, 4))


def has_code(user_id):
    r = _c.execute("SELECT recovery FROM users WHERE id=?", (user_id,)).fetchone()
    return bool(r and r["recovery"])


def recover(name, code, password):
    """Cambia la password se nome e codice sono giusti. Restituisce l'utente, oppure None
    senza dire quale dei due era sbagliato."""
    r = _c.execute("SELECT id,recovery FROM users WHERE username=?", ((name or "").lower(),)).fetchone()
    given = _print(_clean(code))
    if not r or not r["recovery"] or not hmac.compare_digest(given, r["recovery"]):
        return None
    # Ricontrolla l'impronta nello stesso UPDATE: due richieste insieme non possono usare lo stesso codice.
    salt = secrets.token_bytes(16)
    cur = _c.execute("UPDATE users SET salt=?, hash=?, recovery=NULL WHERE id=? AND recovery=?",
                     (salt.hex(), auth._scrypt(password, salt).hex(), r["id"], given))
    if not cur.rowcount:
        _c.commit()
        return None
    _c.execute("DELETE FROM sessions WHERE user_id=?", (r["id"],))  # chi era entrato con la vecchia password esce
    _c.commit()
    return auth.get_user(r["id"])
