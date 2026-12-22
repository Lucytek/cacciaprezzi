"""Database SQLite a file singolo: storico prezzi (condiviso), lista desideri e notifiche (per utente)."""
import json
import sqlite3
import statistics
import time
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
DATA.mkdir(exist_ok=True)


def _only_owner():
    """Database e cartella leggibili solo dall'utente del servizio. I file -wal e -shm che SQLite crea dopo
    prendono gli stessi permessi del database: per questo si fa prima di aprirlo."""
    DATA.chmod(0o700)
    (DATA / "prezzi.db").touch()
    for file in DATA.glob("prezzi.db*"):
        file.chmod(0o600)


_only_owner()
_db = sqlite3.connect(DATA / "prezzi.db", check_same_thread=False)
_db.row_factory = sqlite3.Row
_db.executescript("""
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA cache_size=-2000;
CREATE TABLE IF NOT EXISTS prices(
  key TEXT, ts INTEGER, total REAL, shop TEXT, shops INTEGER);
CREATE INDEX IF NOT EXISTS prices_key ON prices(key, ts);
CREATE TABLE IF NOT EXISTS wishlist(
  id INTEGER PRIMARY KEY, user_id INTEGER, key TEXT, query TEXT, title TEXT, image TEXT,
  urls TEXT, target REAL, added_price REAL, last_price REAL, notified_price REAL,
  best_shop TEXT, best_url TEXT, created INTEGER, checked INTEGER,
  UNIQUE(user_id, key));
CREATE TABLE IF NOT EXISTS subs(endpoint TEXT PRIMARY KEY, data TEXT, created INTEGER, user_id INTEGER);
CREATE TABLE IF NOT EXISTS ext_source(key TEXT PRIMARY KEY, url TEXT, checked INTEGER);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS amazon_prices(key TEXT, ts INTEGER, total REAL, url TEXT);
CREATE INDEX IF NOT EXISTS amazon_prices_key ON amazon_prices(key, ts);
CREATE TABLE IF NOT EXISTS shop_codes(key TEXT PRIMARY KEY, ts INTEGER, data TEXT);
""")


def _cols(table):
    return [r["name"] for r in _db.execute(f"PRAGMA table_info({table})")]


# Migrazione dalla versione con un solo utente.
if "user_id" not in _cols("wishlist"):
    _db.executescript("""
    ALTER TABLE wishlist RENAME TO wishlist_old;
    CREATE TABLE wishlist(
      id INTEGER PRIMARY KEY, user_id INTEGER, key TEXT, query TEXT, title TEXT, image TEXT,
      urls TEXT, target REAL, added_price REAL, last_price REAL, notified_price REAL,
      best_shop TEXT, best_url TEXT, created INTEGER, checked INTEGER,
      UNIQUE(user_id, key));
    INSERT INTO wishlist(id,user_id,key,query,title,image,urls,target,added_price,last_price,
      notified_price,best_shop,best_url,created,checked)
      SELECT id,NULL,key,query,title,image,urls,target,added_price,last_price,
      notified_price,best_shop,best_url,created,checked FROM wishlist_old;
    DROP TABLE wishlist_old;
    """)
if "user_id" not in _cols("subs"):
    _db.execute("ALTER TABLE subs ADD COLUMN user_id INTEGER")
if "why" not in _cols("wishlist"):
    # Motivo per cui un prodotto della lista non ha prezzi (JSON), mostrato al posto di "nessun prezzo".
    _db.execute("ALTER TABLE wishlist ADD COLUMN why TEXT")
if "amz_notified" not in _cols("wishlist"):
    # Prezzo Amazon già segnalato con una notifica: uno sconto si annuncia una volta sola.
    _db.execute("ALTER TABLE wishlist ADD COLUMN amz_notified REAL")
_db.commit()


def now():
    return int(time.time())


# ---------- storico (condiviso tra utenti: sono prezzi di mercato) ----------

def record_price(key, total, shop, shops):
    last = _db.execute("SELECT ts,total FROM prices WHERE key=? ORDER BY ts DESC LIMIT 1", (key,)).fetchone()
    # Al massimo un punto ogni 3 ore, salvo cambi di prezzo.
    if last and now() - last["ts"] < 3 * 3600 and abs(last["total"] - total) < 0.01:
        return
    _db.execute("INSERT INTO prices VALUES(?,?,?,?,?)", (key, now(), total, shop, shops))
    _db.commit()


def history(key, days=365):
    rows = _db.execute("SELECT ts,total,shop FROM prices WHERE key=? AND ts>? ORDER BY ts",
                       (key, now() - days * 86400)).fetchall()
    return [dict(r) for r in rows]


# ---------- sconti Amazon ----------

AMZ_DAYS = 30        # periodo con cui si confronta il prezzo di oggi
AMZ_MIN_DAYS = 7     # giorni di prezzi visti prima di poter parlare di sconto
AMZ_MIN_PCT = 5      # sotto questa soglia è una normale oscillazione
AMZ_FRESH = 24 * 3600


def amazon_record(key, total, url):
    """total None = Amazon non lo vende in questo momento (si segna solo quando smette)."""
    last = _db.execute("SELECT ts,total FROM amazon_prices WHERE key=? ORDER BY ts DESC, rowid DESC LIMIT 1", (key,)).fetchone()
    if total is None and (not last or last["total"] is None):
        return
    if last and last["total"] is not None and total is not None \
            and now() - last["ts"] < 3 * 3600 and abs(last["total"] - total) < 0.01:
        return
    _db.execute("INSERT INTO amazon_prices VALUES(?,?,?,?)", (key, now(), total, url))
    _db.commit()


def amazon_info(key):
    """Prezzo Amazon di adesso confrontato con quello abituale: la mediana dei prezzi giornalieri visti
    nei 30 giorni precedenti, oggi escluso. None se Amazon non lo vende o il dato è vecchio."""
    last = _db.execute("SELECT * FROM amazon_prices WHERE key=? ORDER BY ts DESC, rowid DESC LIMIT 1", (key,)).fetchone()
    if not last or last["total"] is None or now() - last["ts"] > AMZ_FRESH:
        return None
    days = [r["t"] for r in _db.execute(
        "SELECT MIN(total) t FROM amazon_prices WHERE key=? AND total IS NOT NULL AND ts>? "
        "AND date(ts,'unixepoch','localtime')<date(?,'unixepoch','localtime') "
        "GROUP BY date(ts,'unixepoch','localtime')", (key, now() - AMZ_DAYS * 86400, now()))]
    out = {"price": last["total"], "url": last["url"], "days": len(days), "min_days": AMZ_MIN_DAYS,
           "usual": None, "pct": 0, "deal": False, "lowest": False}
    if len(days) >= AMZ_MIN_DAYS:
        usual = round(statistics.median(days), 2)
        pct = (usual - last["total"]) / usual * 100
        out.update(usual=usual, pct=round(pct), deal=pct >= AMZ_MIN_PCT, lowest=last["total"] < min(days) - 0.009)
    return out


def ext_source_get(key):
    r = _db.execute("SELECT url, checked FROM ext_source WHERE key=?", (key,)).fetchone()
    return dict(r) if r else None


def ext_source_set(key, url):
    _db.execute("INSERT OR REPLACE INTO ext_source VALUES(?,?,?)", (key, url or "", now()))
    _db.commit()


# ---------- codici sconto ----------

CODES_KEEP = 30 * 86400  # i negozi non più cercati si dimenticano


def codes_get(key):
    r = _db.execute("SELECT ts, data FROM shop_codes WHERE key=?", (key,)).fetchone()
    return {"ts": r["ts"], "data": json.loads(r["data"])} if r else None


def codes_set(key, data):
    _db.execute("DELETE FROM shop_codes WHERE ts<?", (now() - CODES_KEEP,))
    _db.execute("INSERT OR REPLACE INTO shop_codes VALUES(?,?,?)", (key, now(), json.dumps(data)))
    _db.commit()


# ---------- lista desideri (per utente) ----------

def _row(r):
    d = dict(r)
    d["urls"] = json.loads(d["urls"] or "[]")
    try:
        d["why"] = json.loads(d.get("why") or "null")
    except ValueError:
        d["why"] = None
    return d


def wish_list(user_id):
    return [_row(r) for r in _db.execute("SELECT * FROM wishlist WHERE user_id=? ORDER BY created DESC", (user_id,))]


def wish_keys(user_id):
    return {r["key"] for r in _db.execute("SELECT key FROM wishlist WHERE user_id=?", (user_id,))}


def wish_count():
    return _db.execute("SELECT COUNT(*) n FROM wishlist").fetchone()["n"]


def wish_get(wid, user_id=None):
    if user_id is None:
        r = _db.execute("SELECT * FROM wishlist WHERE id=?", (wid,)).fetchone()
    else:
        r = _db.execute("SELECT * FROM wishlist WHERE id=? AND user_id=?", (wid, user_id)).fetchone()
    return _row(r) if r else None


def wish_add(user_id, key, query, title, image, urls, price, shop, url, target):
    _db.execute("""INSERT INTO wishlist(user_id,key,query,title,image,urls,target,added_price,last_price,
                   notified_price,best_shop,best_url,created,checked)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(user_id,key) DO UPDATE SET urls=excluded.urls, target=excluded.target,
                   title=excluded.title, image=excluded.image""",
                (user_id, key, query, title, image, json.dumps(urls), target, price, price, price,
                 shop, url, now(), now()))
    _db.commit()


def wish_update(wid, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    _db.execute(f"UPDATE wishlist SET {cols} WHERE id=?", (*fields.values(), wid))
    _db.commit()


def wish_delete(wid):
    _db.execute("DELETE FROM wishlist WHERE id=?", (wid,))
    _db.commit()


def wish_without_source():
    """Prodotti della lista per cui non si è ancora cercato lo storico passato."""
    rows = _db.execute("SELECT w.id FROM wishlist w LEFT JOIN ext_source e ON e.key=w.key "
                       "WHERE e.key IS NULL ORDER BY w.created")
    return [r["id"] for r in rows]


def wish_due(hours):
    rows = _db.execute("SELECT id FROM wishlist WHERE checked<? ORDER BY checked", (now() - hours * 3600,))
    return [r["id"] for r in rows]


# ---------- notifiche (per utente) ----------

def sub_add(sub, user_id):
    _db.execute("INSERT OR REPLACE INTO subs(endpoint,data,created,user_id) VALUES(?,?,?,?)",
                (sub["endpoint"], json.dumps(sub), now(), user_id))
    _db.commit()


def sub_users():
    """Utenti che hanno almeno un dispositivo con le notifiche attive."""
    return [r["user_id"] for r in _db.execute("SELECT DISTINCT user_id FROM subs WHERE user_id IS NOT NULL")]


def meta_get(key):
    r = _db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r["value"] if r else None


def meta_set(key, value):
    _db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, value))
    _db.commit()


def sub_for(user_id):
    return [json.loads(r["data"]) for r in _db.execute("SELECT data FROM subs WHERE user_id=?", (user_id,))]


def sub_delete(endpoint):
    _db.execute("DELETE FROM subs WHERE endpoint=?", (endpoint,))
    _db.commit()
