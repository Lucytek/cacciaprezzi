"""Notifiche push del browser (Web Push con chiavi VAPID generate in locale, nessun servizio esterno a pagamento)."""
import asyncio
import base64
import json
import os
import urllib.parse

from . import db

KEY_FILE = db.DATA / "vapid_private.pem"
PUB_FILE = db.DATA / "vapid_public.txt"
CONTACT = os.environ.get("PUSH_CONTACT", "mailto:admin@localhost")

# I servizi di notifica dei browser: l'indirizzo lo manda il telefono, e senza elenco il server scriverebbe ovunque.
SERVICES = ("push.apple.com", "fcm.googleapis.com", "push.services.mozilla.com", "notify.windows.com")


def is_push_service(endpoint):
    try:
        u = urllib.parse.urlsplit(endpoint)
        host, port = u.hostname or "", u.port
    except (ValueError, AttributeError, TypeError):
        return False
    return (u.scheme == "https" and port in (None, 443) and "@" not in u.netloc and "\\" not in endpoint
            and any(host == s or host.endswith("." + s) for s in SERVICES))


def _ensure_keys():
    if KEY_FILE.exists() and PUB_FILE.exists():
        return PUB_FILE.read_text().strip()
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    KEY_FILE.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                           serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    os.chmod(KEY_FILE, 0o600)
    raw = key.public_key().public_bytes(serialization.Encoding.X962,
                                        serialization.PublicFormat.UncompressedPoint)
    pub = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    PUB_FILE.write_text(pub)
    return pub


def public_key():
    return _ensure_keys()


def _send_sync(payload, user_id):
    from pywebpush import webpush, WebPushException  # import solo quando serve
    _ensure_keys()
    sent = 0
    for sub in db.sub_for(user_id):
        if not is_push_service(sub.get("endpoint")):
            continue
        try:
            webpush(sub, json.dumps(payload), vapid_private_key=str(KEY_FILE),
                    vapid_claims={"sub": CONTACT}, ttl=86400, timeout=10)
            sent += 1
        except WebPushException as e:
            code = getattr(e.response, "status_code", None)
            if code in (404, 410):
                db.sub_delete(sub["endpoint"])
        except Exception:
            pass
    return sent


async def send(user_id, title, body, url="/"):
    """Invia la notifica solo ai dispositivi dell'utente indicato."""
    payload = {"title": title, "body": body, "url": url}
    sent = await asyncio.to_thread(_send_sync, payload, user_id)
    hook = os.environ.get("NOTIFY_WEBHOOK")  # opzionale, es. un webhook di n8n
    if hook:
        try:
            from curl_cffi.requests import AsyncSession
            async with AsyncSession() as s:
                await s.post(hook, json=payload, timeout=10)
        except Exception:
            pass
    return sent
