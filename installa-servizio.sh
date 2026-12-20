#!/usr/bin/env bash
# Installa Cacciaprezzi come servizio di sistema e lo pubblica in HTTPS solo dentro Tailscale.
# Uso: sudo bash installa-servizio.sh
set -euo pipefail

UTENTE="${SUDO_USER:-$(logname)}"
DIR="/home/$UTENTE/prezzi"
DOMINIO="$(tailscale status --json | python3 -c 'import sys,json; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"

if [ "$(id -u)" -ne 0 ]; then echo "Avvialo con sudo"; exit 1; fi

echo "== Dipendenze Python"
sudo -u "$UTENTE" "$DIR/venv/bin/pip" install -q -r "$DIR/requirements.txt"
sudo -u "$UTENTE" "$DIR/venv/bin/python" "$DIR/tools/make_icons.py"

echo "== Servizio systemd"
cat > /etc/systemd/system/cacciaprezzi.service <<EOF
[Unit]
Description=Cacciaprezzi (confronto prezzi)
After=network-online.target
Wants=network-online.target

[Service]
User=$UTENTE
WorkingDirectory=$DIR
ExecStart=$DIR/venv/bin/python -m app.main
Restart=always
RestartSec=10
Environment=PYTHONUNBUFFERED=1
Environment=MALLOC_ARENA_MAX=2
Environment=HOST=127.0.0.1
Environment=PORT=8787
Environment=CHECK_HOURS=6
Environment=PUSH_CONTACT=https://$DOMINIO
# Limiti di sicurezza: non può mai prendersi più di così
MemoryHigh=200M
MemoryMax=350M
CPUQuota=150%
Nice=10
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=$DIR/data
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
mkdir -p "$DIR/data" && chown "$UTENTE": "$DIR/data"
systemctl daemon-reload
systemctl enable --now cacciaprezzi.service
systemctl --no-pager --lines=0 status cacciaprezzi.service || true
# /api/health è solo per l'amministratore: per sapere se il server risponde si usa /api/auth, che è pubblica
curl -fsS --retry 10 --retry-delay 1 --retry-connrefused http://127.0.0.1:8787/api/auth && echo

echo "== HTTPS privato con Tailscale (solo i tuoi dispositivi)"
if tailscale serve --bg --https=443 http://127.0.0.1:8787; then
  echo
  echo "Fatto. Apri dal telefono (con Tailscale attivo): https://$DOMINIO"
else
  echo
  echo "Tailscale non ha i certificati HTTPS attivi. Attivali in https://login.tailscale.com/admin/dns"
  echo "(sezione 'HTTPS Certificates' → Enable), poi rilancia questo script."
fi
