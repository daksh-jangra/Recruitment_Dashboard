#!/bin/sh
# Runs all plugin tests against the local Docker site (fake data only).
#
# It activates the plugin, makes sure an "Apply" page with the form exists,
# and RESETS LOCAL TEST STATE: deletes all transients (rate limits), empties
# the local outbox, and clears the local debug log. Never point this at a
# site with real applications.
set -eu
cd "$(dirname "$0")/../../local-wp"

wp() { docker compose exec -T -u www-data wordpress wp "$@"; }

if [ "$(wp eval 'echo wp_get_environment_type();')" != "local" ]; then
  echo "Refusing to run: WordPress environment type is not 'local'." >&2
  exit 1
fi

wp plugin activate sqf-application-form >/dev/null
PAGE_ID="$(wp post list --post_type=page --name=apply --field=ID)"
if [ -z "$PAGE_ID" ]; then
  PAGE_ID="$(wp post create --post_type=page --post_status=publish --post_title='Apply' \
    --post_name=apply --post_content='[sqf_application_form]' --porcelain)"
fi

wp transient delete --all >/dev/null
docker compose exec -T wordpress sh -c 'rm -rf /var/sqf-outbox/* && rm -f /var/log/wordpress/debug.log'
# Recreate as www-data: a root-owned log would silently stop WordPress logging.
docker compose exec -T -u www-data wordpress sh -c ': > /var/log/wordpress/debug.log'
started="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

status=0
echo "### Unit and security tests"
docker compose exec -T wordpress php /opt/sqf-tests/unit.php || status=1
echo
echo "### HTTP security tests (page id $PAGE_ID)"
docker compose exec -T -e SQF_PAGE_ID="$PAGE_ID" wordpress php /opt/sqf-tests/http.php || status=1
echo
echo "### Delivery to the HR dashboard (WordPress cron, admin page; fake dashboard)"
wp eval-file /opt/sqf-tests/delivery.php || status=1

echo
echo "### Container (Apache/PHP) log contains no applicant data"
hits="$(docker compose logs --no-log-prefix --since "$started" wordpress 2>&1 \
  | grep -ciE 'Testkumari|example\.test|9876543210|98765 43210|122001|Fake Street|1994-05-17|Asha CV' || true)"
if [ "$hits" = "0" ]; then
  echo "  PASS  no fake applicant data in the container log"
else
  echo "  FAIL  $hits container log line(s) contain fake applicant data"
  status=1
fi
echo
echo "### Job list matches the dashboard's seed list (local-frappe/seed/positions.json)"
plugin_jobs="$(wp eval 'echo wp_json_encode( SQF_Config::jobs() );')"
if PLUGIN_JOBS="$plugin_jobs" python3 -I - ../local-frappe/seed/positions.json <<'PY'
import json, os, sys
plugin = json.loads(os.environ["PLUGIN_JOBS"])
seed = {p["post_id"]: p for p in json.load(open(sys.argv[1], encoding="utf-8"))}
bad = sorted(set(plugin) ^ set(seed))
bad += [i for i in plugin if i in seed and (plugin[i]["title"], plugin[i]["category"], plugin[i]["open"])
        != (seed[i]["title"], seed[i]["category"], seed[i]["open"])]
long_dash = [i for i in plugin if "\u2013" in plugin[i]["title"] or "\u2014" in plugin[i]["title"]]
for i in bad: print("  FAIL  differs between plugin and dashboard seed: " + i)
for i in long_dash: print("  FAIL  long dash in job title: " + i)
if not bad and not long_dash:
    print("  PASS  all %d posts have the same ID, title, category and open flag on both sides" % len(plugin))
    print("  PASS  no job title uses a long dash")
sys.exit(1 if bad or long_dash else 0)
PY
then :; else status=1; fi
exit $status
