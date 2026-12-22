"""Lavori in sottofondo: avviso di nuova versione, controllo periodico della lista desideri e dei codici sconto."""
import asyncio
import gc
import logging

from . import codes, db, push
from .config import APP_VERSION, CHECK_HOURS
from .wish_check import amazon_history_for, check_item

log = logging.getLogger("prezzi")

UPDATE_PUSH = {  # testo della notifica push mandata una volta a ogni nuova versione
    "1.2": "Novità: controllo AI dei risultati, meno offerte sbagliate. Apri l'app per i dettagli.",
    "1.5": "Novità: offerte eBay, importazione della lista Amazon e ricerca più completa. Apri l'app per i dettagli.",
    "1.6": "Novità: link Amazon corti, e quando un prodotto non ha prezzi ora vedi il perché. Apri l'app per i dettagli.",
    "1.7": "Novità: ti avviso quando un prodotto della lista costa meno del solito su Amazon. Apri l'app per i dettagli.",
    "1.8": "Novità: sezione Codici, con i codici sconto confermati dei negozi. Apri l'app per i dettagli.",
    "1.9": "Password dimenticata? Ora c'è il codice di recupero\nPuoi eliminare il tuo account dall'app\nNuova pagina Privacy e assistenza",
    "2.0": "Ora chiunque può creare il suo account\nCerca un prodotto dal codice a barre\nCondividi l'offerta migliore\nScarica la tua lista in un file",
    "2.0.1": "Corretta la ricerca: non propone più una capacità diversa da quella cercata",
    "2.0.2": "Più sicurezza: dati e collegamenti sono protetti meglio",
}


async def announce_version():
    """Una sola notifica per versione a chi ha le notifiche attive. Il server ricorda di averla mandata."""
    if db.meta_get("announced_version") == APP_VERSION:
        return
    title = f"Nuova Versione {APP_VERSION}"
    body = UPDATE_PUSH.get(APP_VERSION, "Apri l'app per scoprire le novità.")
    sent = 0
    for uid in db.sub_users():
        sent += await push.send(uid, title, body, "/")
    # Segnata anche se nessuno l'ha ricevuta: non deve ripartire a ogni riavvio.
    db.meta_set("announced_version", APP_VERSION)
    log.warning("avviso versione %s inviato a %d dispositivi", APP_VERSION, sent)


async def scheduler(app):
    async def loop():
        await asyncio.sleep(30)
        try:
            await announce_version()
        except Exception:
            log.exception("avviso nuova versione")
        await asyncio.sleep(30)
        while True:
            try:
                for wid in db.wish_due(CHECK_HOURS):
                    w = db.wish_get(wid)
                    if w:
                        await check_item(w)
                        await asyncio.sleep(20)  # niente raffiche di richieste
                # Storico passato: cerca con calma la pagina di un solo prodotto per giro,
                # così "Andamento" è pronto quando lo apri e i motori di ricerca non si insospettiscono.
                for wid in db.wish_without_source():
                    w = db.wish_get(wid)
                    if w:
                        await amazon_history_for(w)
                    break
                await codes.refresh_one(codes.SLOW)
                gc.collect()
            except Exception:
                log.exception("controllo lista desideri")
            await asyncio.sleep(30 * 60)
    tasks = [asyncio.create_task(loop()), asyncio.create_task(codes.keep_ready())]
    yield
    for task in tasks:
        task.cancel()
