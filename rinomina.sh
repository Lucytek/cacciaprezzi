#!/usr/bin/env bash
# Rinomina il mini PC in Tailscale e sposta Cacciaprezzi sul nuovo indirizzo.
# Uso: sudo bash rinomina.sh NUOVO_NOME
set -euo pipefail

NUOVO="${1:?Uso: sudo bash rinomina.sh NUOVO_NOME}"
if [ "$(id -u)" -ne 0 ]; then echo "Avvialo con sudo"; exit 1; fi

dominio() { tailscale status --json | python3 -c 'import sys,json; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))'; }
VECCHIO="$(dominio)"
echo "Indirizzo attuale: https://$VECCHIO"

echo "== 1. Rinomino il mini PC in Tailscale: $NUOVO"
tailscale funnel reset || true
tailscale set --hostname="$NUOVO"
for i in $(seq 1 15); do
  D="$(dominio)"
  [[ "$D" == "$NUOVO".* ]] && break
  sleep 2
done
D="$(dominio)"
if [[ "$D" != "$NUOVO".* ]]; then
  echo "Il nome in Tailscale è ancora $D."
  echo "Probabilmente era stato impostato a mano nel pannello: rinominalo in https://login.tailscale.com/admin/machines"
  echo "(menu ⋯ del mini PC → Edit machine name → $NUOVO), poi rilancia questo script."
  tailscale funnel --bg http://127.0.0.1:8787 || true
  exit 1
fi
echo "Nuovo nome: $D"

echo "== 2. Aggiorno il servizio"
sed -i "s|^Environment=PUSH_CONTACT=.*|Environment=PUSH_CONTACT=https://$D|" /etc/systemd/system/cacciaprezzi.service
systemctl daemon-reload
systemctl restart cacciaprezzi.service
sleep 2
systemctl is-active cacciaprezzi.service

echo "== 3. Riattivo Funnel sul nuovo indirizzo"
tailscale funnel --bg http://127.0.0.1:8787
tailscale funnel status
echo
echo "Fatto. Nuovo indirizzo: https://$D"
echo "Il vecchio (https://$VECCHIO) non funziona più. Il certificato del nuovo nome può richiedere 1-2 minuti."
