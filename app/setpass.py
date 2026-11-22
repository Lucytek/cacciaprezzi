"""Compatibilità con la vecchia versione: ora gli account si gestiscono con  python -m app.utenti"""
import sys

from . import auth, utenti

if __name__ == "__main__":
    if not auth.is_configured():
        print("Creo l'account amministratore.")
        name = input("Nome utente (es. lucy): ").strip().lower() or "admin"
        if not auth.valid_name(name):
            sys.exit("Nome non valido: 3-32 caratteri tra lettere minuscole, numeri, punto, trattino.")
        auth.add_user(name, utenti.ask_password(), admin=True)
        print(f"Amministratore {name} creato.")
    else:
        print(utenti.__doc__)
