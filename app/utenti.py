"""Gestione account di Cacciaprezzi.

Uso (dal mini PC):
  cd ~/prezzi && ./venv/bin/python -m app.utenti elenco
  ./venv/bin/python -m app.utenti aggiungi NOME            # utente normale
  ./venv/bin/python -m app.utenti aggiungi NOME --admin    # amministratore
  ./venv/bin/python -m app.utenti password NOME            # cambia password
  ./venv/bin/python -m app.utenti rinomina VECCHIO NUOVO
  ./venv/bin/python -m app.utenti admin NOME si|no         # dà o toglie il ruolo amministratore
  ./venv/bin/python -m app.utenti codice NOME              # nuovo codice di recupero della password
  ./venv/bin/python -m app.utenti elimina NOME             # cancella account, lista e notifiche
Dopo aggiungi/rinomina/elimina non serve riavviare il servizio.
"""
import datetime as dt
import getpass
import sys

from . import auth, recovery


def ask_password():
    p1 = getpass.getpass("Password (minimo 10 caratteri): ")
    if len(p1) < 10:
        sys.exit("Troppo corta: usa almeno 10 caratteri.")
    if p1 != getpass.getpass("Ripeti la password: "):
        sys.exit("Le due password non coincidono.")
    return p1


def print_code(uid):
    """Il codice serve se si dimentica la password: va consegnato alla persona, qui non resta salvato."""
    print(f"Codice di recupero: {recovery.new_code(uid)}  (consegnalo alla persona: non verrà più mostrato)")


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "aiuto"):
        print(__doc__)
        return
    cmd, args = argv[0], argv[1:]
    try:
        if cmd == "elenco":
            for u in auth.list_users():
                quando = dt.datetime.fromtimestamp(u["created"] or 0).strftime("%d/%m/%Y")
                print(f"{u['username']:20} {'amministratore' if u['is_admin'] else 'utente':15} creato {quando}")
        elif cmd == "aggiungi" and args:
            if auth.find_user(args[0]):
                sys.exit("Esiste già un utente con questo nome.")
            if not auth.valid_name(args[0].lower()):
                sys.exit("Nome non valido: 3-32 caratteri tra lettere minuscole, numeri, punto, trattino.")
            auth.add_user(args[0], ask_password(), admin="--admin" in args)
            print(f"Utente {args[0].lower()} creato.")
            print_code(auth.find_user(args[0])["id"])
        elif cmd == "password" and args:
            if not auth.find_user(args[0]):
                sys.exit("Utente inesistente.")
            auth.set_password(args[0], ask_password())
            print("Password cambiata. Quell'utente dovrà rifare l'accesso sui suoi dispositivi.")
        elif cmd == "codice" and args:
            u = auth.find_user(args[0])
            if not u:
                sys.exit("Utente inesistente.")
            print_code(u["id"])
        elif cmd == "rinomina" and len(args) == 2:
            auth.rename_user(args[0], args[1])
            print(f"Ora si chiama {args[1].lower()}.")
        elif cmd == "admin" and len(args) == 2:
            auth.set_admin(args[0], args[1].lower() in ("si", "sì", "yes", "1"))
            print("Ruolo aggiornato.")
        elif cmd == "elimina" and args:
            if input(f"Eliminare {args[0]} con la sua lista desideri? Scrivi il nome per confermare: ").strip().lower() != args[0].lower():
                sys.exit("Annullato.")
            auth.delete_user(args[0])
            print("Utente eliminato.")
        else:
            print(__doc__)
    except ValueError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main(sys.argv[1:])
