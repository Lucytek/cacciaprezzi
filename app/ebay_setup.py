"""Inserisce (o sostituisce) le chiavi delle API eBay e verifica che funzionino.
Uso:  cd ~/prezzi && ./venv/bin/python -m app.ebay_setup
Le chiavi non vengono mostrate mentre le scrivi e restano solo in data/ebay.json sul server."""
import asyncio
import getpass
import sys

from . import ebay


def main():
    print("Chiavi API eBay (Production keyset su developer.ebay.com → Application Keysets).")
    cid = getpass.getpass("App ID (Client ID): ").strip()
    secret = getpass.getpass("Cert ID (Client Secret): ").strip()
    if not cid or not secret:
        sys.exit("Chiavi mancanti: niente salvato.")
    ebay.save_keys(cid, secret)
    print("Chiavi salvate. Provo una ricerca su eBay.it…")
    offers = asyncio.run(ebay.search("lego"))
    if ebay.last_error:
        print(f"Le chiavi non funzionano ancora: {ebay.last_error}")
        print("Controlla di aver copiato le chiavi di PRODUCTION (non Sandbox) e riprova.")
        sys.exit(1)
    print(f"Funziona: {len(offers)} offerte trovate per 'lego'. Riavvia il servizio per usarle nell'app.")


if __name__ == "__main__":
    main()
