#!/bin/sh
# Creates and configures the local HR site (fake data only). Safe to re-run.
#   1. creates the site with ERPNext, HRMS and recruitment_dashboard;
#   2. runs seed/setup_site.py: fake company, public job form off, ingest
#      role and user, one Job Opening per plugin post (seed/positions.json),
#      the HR screen roles and fake HR test users (phase 3).
# Requires the stack to be running: docker compose up -d --wait
# Usage: local-frappe/setup-site.sh
set -eu
cd "$(dirname "$0")"

set -a
. ./.env
set +a

dc() { docker compose "$@"; }

if dc exec -T backend test -d "sites/$FRAPPE_SITE_NAME"; then
  echo "Site $FRAPPE_SITE_NAME already exists."
else
  echo "Creating site $FRAPPE_SITE_NAME (several minutes)..."
  # Passwords travel as environment variables, not command-line text.
  dc exec -T -e DB_ROOT_PASSWORD -e FRAPPE_ADMIN_PASSWORD -e FRAPPE_SITE_NAME backend \
    bash -c 'bench new-site "$FRAPPE_SITE_NAME" \
      --mariadb-user-host-login-scope=% \
      --db-root-password "$DB_ROOT_PASSWORD" \
      --admin-password "$FRAPPE_ADMIN_PASSWORD" \
      --install-app erpnext --install-app hrms --install-app recruitment_dashboard \
      --set-default'
fi

apps="$(dc exec -T backend bench --site "$FRAPPE_SITE_NAME" list-apps | awk 'NF {print $1}' | sort | tr '\n' ' ')"
if [ "$apps" != "erpnext frappe hrms recruitment_dashboard " ]; then
  echo "Unexpected apps on the site: $apps" >&2
  exit 1
fi

echo "Configuring the site..."
SQF_POSITIONS_JSON="$(cat seed/positions.json)"
export SQF_POSITIONS_JSON
dc exec -T -e FRAPPE_SITE_NAME -e RECRUITMENT_INGEST_USER -e SQF_POSITIONS_JSON -e HIRING_TEST_PASSWORD backend \
  env/bin/python - < seed/setup_site.py

# New sites start with background jobs paused; queued work (for example
# deferred Error Log entries) only runs once the scheduler is enabled.
dc exec -T backend bench --site "$FRAPPE_SITE_NAME" enable-scheduler

echo "Done. Sign in at http://127.0.0.1:${FRAPPE_HTTP_PORT} as Administrator"
echo "(password: FRAPPE_ADMIN_PASSWORD in local-frappe/.env)."
