#!/bin/bash
# Turns off the test logins used while building the dashboard (addresses
# ending in +admin@, +manager@ or +interviewer@). Run it once the real HR
# Admin has signed in (guide 10, "First things staff must do", step 3).
# Nothing is deleted: the accounts are switched off and signed out, and
# their history stays.
#
#   ./disable-test-logins.sh           ask, then turn them off
#   ./disable-test-logins.sh --check   only show how many are still on
set -euo pipefail
cd "$(dirname "$0")"
export FRAPPE_SITE_NAME="$(grep '^FRAPPE_SITE_NAME=' .env | cut -d= -f2-)"
MODE="${1:-}"
if [ "$MODE" != "--check" ]; then
  read -r -p "Has the real HR Admin signed in successfully? Type yes to turn off the test logins: " answer
  [ "$answer" = "yes" ] || { echo "Nothing changed."; exit 0; }
  MODE="--apply"
fi
export MODE
docker compose exec -T -e FRAPPE_SITE_NAME -e MODE backend env/bin/python - <<'EOF'
import os
os.chdir("/home/frappe/frappe-bench/sites")
import frappe
from frappe.sessions import clear_sessions

TEST_ENDINGS = ("+admin", "+manager", "+interviewer")
frappe.init(site=os.environ["FRAPPE_SITE_NAME"], sites_path=".")
frappe.connect()
try:
    on = [u for u in frappe.get_all("User", filters={"enabled": 1}, pluck="name")
          if u.split("@")[0].endswith(TEST_ENDINGS)]
    if os.environ["MODE"] == "--check":
        print(f"Test logins still on: {len(on)}")
    else:
        for user in on:
            frappe.db.set_value("User", user, "enabled", 0)
            clear_sessions(user=user, force=True)
        frappe.db.commit()
        print(f"Turned off {len(on)} test login(s). Test logins still on: 0")
finally:
    frappe.destroy()
EOF
