#!/bin/sh
# Creates local-frappe/.env from .env.example, replacing every "change-me"
# with a random hex value. If .env already exists, it is never overwritten:
# only settings that are missing from it (new in .env.example) are added,
# with fresh random values. Existing values are left exactly as they are.
set -eu
cd "$(dirname "$0")"

umask 077

fill() {
  case "$1" in
    *=change-me) printf '%s=%s\n' "${1%%=*}" "$(openssl rand -hex 32)" ;;
    *) printf '%s\n' "$1" ;;
  esac
}

if [ ! -e .env ]; then
  tmp="$(mktemp .env.XXXXXX)"
  while IFS= read -r line || [ -n "$line" ]; do
    fill "$line"
  done < .env.example > "$tmp"
  mv "$tmp" .env
  echo "Created local-frappe/.env with random local secrets (permissions 600)."
  exit 0
fi

added=0
while IFS= read -r line || [ -n "$line" ]; do
  case "$line" in
    ''|'#'*) continue ;;
    *=*) ;;
    *) continue ;;
  esac
  key="${line%%=*}"
  if ! grep -q "^${key}=" .env; then
    fill "$line" >> .env
    added=$((added + 1))
    echo "Added missing setting $key to local-frappe/.env."
  fi
done < .env.example
chmod 600 .env
if [ "$added" -eq 0 ]; then
  echo ".env already exists and has every setting; left unchanged."
fi
