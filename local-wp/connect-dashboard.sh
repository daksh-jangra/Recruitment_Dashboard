#!/bin/sh
# Connects local WordPress to the local HR dashboard (fake data only).
#   - joins the "sqf-integration" Docker network (compose.dashboard.yaml);
#   - copies the ingest signing secret from ../local-frappe/.env into .env;
#   - points the plugin at http://frappe:8080 (plain http: local network only).
# Both .env files are gitignored. Re-run after rotating the secret.
# Usage: local-wp/connect-dashboard.sh            connect
#        local-wp/connect-dashboard.sh --undo     disconnect
set -eu
cd "$(dirname "$0")"

[ -f .env ] || { echo "local-wp/.env missing: run ./init-env.sh first" >&2; exit 1; }

# Remove earlier settings written by this script.
tmp="$(mktemp)"
grep -v -E '^(COMPOSE_FILE|SQF_DASHBOARD_INGEST_URL|SQF_INGEST_HMAC_SECRET|SQF_INGEST_ALLOW_HTTP)=' .env > "$tmp" || true
cat "$tmp" > .env && rm -f "$tmp"
chmod 600 .env

if [ "${1:-}" = "--undo" ]; then
  docker compose up -d --wait wordpress
  echo "Disconnected: applications now stay in the local outbox."
  exit 0
fi

secret="$(grep -E '^RECRUITMENT_INGEST_HMAC_SECRET=' ../local-frappe/.env | head -n 1 | cut -d= -f2-)"
if [ "${#secret}" -lt 32 ]; then
  echo "No usable RECRUITMENT_INGEST_HMAC_SECRET in local-frappe/.env (run local-frappe/init-env.sh)." >&2
  exit 1
fi
if ! docker network inspect sqf-integration >/dev/null 2>&1; then
  echo "The sqf-integration network does not exist: start the dashboard (cd local-frappe && docker compose up -d --wait)." >&2
  exit 1
fi

{
  echo "COMPOSE_FILE=compose.yaml:compose.dashboard.yaml"
  echo "SQF_DASHBOARD_INGEST_URL=http://frappe:8080/api/method/recruitment_dashboard.api.ingest"
  echo "SQF_INGEST_HMAC_SECRET=$secret"
  echo "SQF_INGEST_ALLOW_HTTP=1"
} >> .env

docker compose up -d --wait wordpress
echo "Connected: WordPress delivers applications to the local HR dashboard."
