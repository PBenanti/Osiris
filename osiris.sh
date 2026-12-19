#!/usr/bin/env bash
# Avvia Osiris su Linux, macOS o GitHub Codespaces.
# Uso:  ./osiris.sh          avvia
#       ./osiris.sh stop     ferma
set -euo pipefail
cd "$(dirname "$0")"
COMPOSE=(docker compose -f docker-compose.dev.yml)

if [ "${1:-start}" = "stop" ]; then
  "${COMPOSE[@]}" down
  exit 0
fi

if [ ! -f .env ]; then
  grep -vE '^(AUTH_SECRET|MASTER_VAULT_KEY_V1|NEO4J_PASSWORD|VITE_API_URL)=' .env.example > .env
  {
    echo "AUTH_SECRET=$(openssl rand -hex 32)"
    echo "MASTER_VAULT_KEY_V1=base64:$(openssl rand -base64 32)"
    echo "NEO4J_PASSWORD=$(openssl rand -hex 12)"
    if [ "${CODESPACES:-}" = "true" ]; then
      # Il browser arriva da un indirizzo inoltrato: l'interfaccia chiama /api
      # sulla stessa origine e il server di sviluppo lo gira al servizio api.
      echo "VITE_API_URL="
      echo "API_PROXY_TARGET=http://api:5001"
      echo "DEV_ALLOWED_HOSTS=.app.github.dev"
    else
      echo "VITE_API_URL=http://localhost:5001"
    fi
  } >> .env
  echo "Creato .env con segreti generati su questa macchina."
fi
for f in flowsint-api/.env flowsint-core/.env flowsint-app/.env; do
  [ -f "$f" ] || cp .env "$f"
done

"${COMPOSE[@]}" up -d --build
echo
if [ "${CODESPACES:-}" = "true" ]; then
  echo "Osiris in avvio: aprire la porta 5173 dalla scheda «Ports» (Porte)."
else
  echo "Osiris in avvio: http://localhost:5173"
fi
