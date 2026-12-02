#!/bin/sh
# Creates local-frappe/.env from .env.example, replacing every "change-me"
# with a random hex value. Refuses to overwrite an existing .env.
set -eu
cd "$(dirname "$0")"

if [ -e .env ]; then
  echo ".env already exists; leaving it unchanged."
  exit 0
fi

umask 077
tmp="$(mktemp .env.XXXXXX)"
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    *=change-me) printf '%s=%s\n' "${line%%=*}" "$(openssl rand -hex 32)" ;;
    *) printf '%s\n' "$line" ;;
  esac
done < .env.example > "$tmp"
mv "$tmp" .env
echo "Created local-frappe/.env with random local secrets (permissions 600)."
