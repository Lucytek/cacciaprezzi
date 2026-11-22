#!/usr/bin/env bash
# Rende Cacciaprezzi raggiungibile da internet (senza Tailscale sul telefono), protetta da password.
# Uso: sudo bash attiva-funnel.sh
set -euo pipefail

UTENTE="${SUDO_USER:-$(logname)}"
DIR="/home/$UTENTE/prezzi"
if [ "$(id -u)" -ne 0 ]; then echo "Avvialo con sudo"; exit 1; fi

echo "== 1. Account dell'app"
configurato() { ( cd "$DIR" && sudo -u "$UTENTE" ./venv/bin/python -c 'from app import auth; import sys; sys.exit(0 if auth.is_configured() else 1)' ); }
if configurato; then
  echo "Account già presenti (gestione: cd $DIR && ./venv/bin/python -m app.utenti)"
else
  ( cd "$DIR" && sudo -u "$UTENTE" ./venv/bin/python -m app.setpass )
fi
configurato || { echo "Senza un account non rendo pubblica l'app. Interrotto."; exit 1; }

echo "== 2. Riavvio del servizio con il nuovo codice (login)"
systemctl restart cacciaprezzi.service
sleep 3
systemctl is-active cacciaprezzi.service
STATO=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:8787/api/wishlist")
if [ "$STATO" != "401" ]; then echo "Il login non risulta attivo (risposta $STATO). Interrotto per sicurezza."; exit 1; fi
echo "Login attivo: senza password le API rispondono 401."

echo "== 3. Tailscale Funnel (accesso pubblico in HTTPS)"
tailscale serve reset || true
if tailscale funnel --bg http://127.0.0.1:8787; then
  DOMINIO="$(tailscale status --json | python3 -c 'import sys,json; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
  echo
  tailscale funnel status
  echo
  echo "Fatto. Apri da qualsiasi dispositivo, anche senza Tailscale: https://$DOMINIO"
  echo "(Il nome pubblico può impiegare qualche minuto a funzionare la prima volta.)"
else
  echo
  echo "Funnel non è abilitato nella tua rete Tailscale. Apri il link mostrato sopra (o la pagina"
  echo "https://login.tailscale.com/admin/acls ) per abilitarlo, poi rilancia questo script."
  # Ripristina almeno l'accesso privato via Tailscale
  tailscale serve --bg --https=443 http://127.0.0.1:8787 || true
fi
