#!/bin/sh
# Builds the local dashboard images:
#   1. fetches the official frappe_docker v4.3.1 build files (checked by commit);
#   2. builds the official "layered" image with ERPNext and HRMS (apps.json);
#   3. adds our recruitment_dashboard app and libmagic (image/Dockerfile).
# The first build downloads and compiles Frappe, ERPNext and HRMS and can take
# 15-30 minutes. Safe to re-run.
# Usage: local-frappe/build.sh
set -eu
cd "$(dirname "$0")"

FRAPPE_DOCKER_REPO=https://github.com/frappe/frappe_docker
FRAPPE_DOCKER_TAG=v4.3.1
FRAPPE_DOCKER_COMMIT=4f015457e258243935982b7148a550f62936e867

if [ ! -e .env ]; then
  echo "local-frappe/.env is missing. Run local-frappe/init-env.sh first." >&2
  exit 1
fi

src=.build/frappe_docker
if [ ! -d "$src/.git" ]; then
  mkdir -p .build
  git clone --quiet --depth 1 --branch "$FRAPPE_DOCKER_TAG" "$FRAPPE_DOCKER_REPO" "$src"
fi
actual="$(git -C "$src" rev-parse HEAD)"
if [ "$actual" != "$FRAPPE_DOCKER_COMMIT" ]; then
  echo "frappe_docker is at $actual, expected $FRAPPE_DOCKER_COMMIT ($FRAPPE_DOCKER_TAG)." >&2
  echo "Delete local-frappe/.build and run this script again." >&2
  exit 1
fi
if [ -n "$(git -C "$src" status --porcelain)" ]; then
  echo "local-frappe/.build/frappe_docker has local changes; delete it and re-run." >&2
  exit 1
fi
echo "Using official frappe_docker $FRAPPE_DOCKER_TAG ($FRAPPE_DOCKER_COMMIT)."

echo "Building the Frappe + ERPNext + HRMS image (slow the first time)..."
docker compose --profile build build frappe-layered

echo "Adding recruitment_dashboard and libmagic..."
docker compose --profile build build frappe-app

echo "Done. Start the stack with: docker compose up -d --wait   (from local-frappe/)"
