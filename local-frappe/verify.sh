#!/bin/sh
# Security and version checks for the local Frappe dashboard stack.
# Read-only: it inspects configuration and the running containers.
# Usage: local-frappe/verify.sh   (exit code 0 = all checks passed)
# Requires the stack to be running: docker compose up -d --wait
set -u
cd "$(dirname "$0")"

pass=0
fail=0
ok()  { pass=$((pass + 1)); printf 'PASS  %s\n' "$1"; }
bad() { fail=$((fail + 1)); printf 'FAIL  %s\n' "$1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (expected '$3', got '$2')"; fi; }

dc() { docker compose "$@"; }
in_backend() { dc exec -T backend "$@"; }

# --- Secrets and config -----------------------------------------------------
if git -C .. check-ignore -q local-frappe/.env; then ok ".env is gitignored"; else bad ".env is not gitignored"; fi
if [ -n "$(git -C .. ls-files local-frappe/.env)" ]; then bad ".env is tracked by git"; else ok ".env is not tracked by git"; fi
perm="$(stat -f '%Lp' .env 2>/dev/null || stat -c '%a' .env)"
check ".env permissions" "$perm" "600"
if git -C .. check-ignore -q local-frappe/.build/x; then ok "downloaded build files are gitignored"; else bad "local-frappe/.build is not gitignored"; fi

leaks=0
while IFS='=' read -r key value; do
  case "$key" in *PASSWORD|*SECRET*|*_KEY) ;; *) continue ;; esac
  [ "${#value}" -ge 16 ] || continue
  if grep -rIlF --exclude=.env --exclude-dir=.git --exclude-dir=.build -- "$value" .. >/dev/null 2>&1; then
    leaks=$((leaks + 1)); printf '      secret from %s found in a repository file\n' "$key"
  fi
done < .env
check "no .env secret appears in any repository file" "$leaks" "0"

# --- Compose configuration (static) ------------------------------------------
cfg="$(dc config --format json 2>/dev/null)"
static="$(printf '%s' "$cfg" | python3 -c '
import json, sys
c = json.load(sys.stdin)
s, n = c["services"], c["networks"]
out = []
published = sorted(k for k, v in s.items() if v.get("ports"))
out.append("published=" + ",".join(published))
fp = s["frontend"]["ports"]
out.append("frontend_bind=" + ",".join(str(p.get("host_ip", "")) + ":" + str(p.get("published")) for p in fp))
inner = ["db", "redis-cache", "redis-queue", "backend", "websocket",
         "queue-short", "queue-long", "scheduler", "configurator"]
out.append("inner_only_internal=" + str(all(list(s[x].get("networks", {})) == ["internal"] for x in inner)))
out.append("internal_is_isolated=" + str(n["internal"].get("internal") is True))
out.append("integration_members=" + ",".join(sorted(k for k, v in s.items() if "integration" in v.get("networks", {}))))
out.append("no_platform_forced=" + str(not any("platform" in v for v in s.values())))
out.append("db_redis_pinned=" + str(all("@sha256:" in s[x]["image"] for x in ["db", "redis-cache", "redis-queue"])))
# ClamAV may be switched off on purpose (RECRUITMENT_SCAN_DISABLED=1, service
# commented out) to save memory on small servers. Check whichever setup is in use.
out.append("clamav_present=" + str("clamav" in s))
if "clamav" in s:
    out.append("clamav_pinned=" + str("@sha256:" in s["clamav"]["image"]))
    out.append("clamav_networks=" + ",".join(sorted(s["clamav"].get("networks", {}))))
out.append("scan_disabled=" + str(s["backend"].get("environment", {}).get("RECRUITMENT_SCAN_DISABLED", "")))
mp = s["mailpit"]
out.append("mailpit_bind=" + ",".join(str(p.get("host_ip", "")) + ":" + str(p.get("published")) + ">" + str(p.get("target")) for p in mp.get("ports", [])))
out.append("mailpit_pinned=" + str("@sha256:" in mp["image"]))
out.append("mailpit_networks=" + ",".join(sorted(mp.get("networks", {}))))
out.append("mailui_members=" + ",".join(sorted(k for k, v in s.items() if "mailui" in v.get("networks", {}))))
out.append("mailpit_read_only=" + str(mp.get("read_only") is True and mp.get("user") == "65534:65534"))
print("\n".join(out))
')"
sv() { printf '%s\n' "$static" | sed -n "s/^$1=//p"; }
http_port="$(grep -E '^FRAPPE_HTTP_PORT=' .env | cut -d= -f2-)"
mail_port="$(grep -E '^MAILPIT_HTTP_PORT=' .env | cut -d= -f2-)"
mail_port="${mail_port:-8025}"
check "only the frontend and the fake mailbox publish a port" "$(sv published)" "frontend,mailpit"
check "frontend bound to loopback on FRAPPE_HTTP_PORT" "$(sv frontend_bind)" "127.0.0.1:$http_port"
if [ "$http_port" = "8080" ]; then bad "FRAPPE_HTTP_PORT must not be 8080 (local WordPress)"; else ok "dashboard port is not 8080"; fi
check "database, Redis, app servers and workers only on the isolated network" "$(sv inner_only_internal)" "True"
check "isolated network has no outside access (internal: true)" "$(sv internal_is_isolated)" "True"
check "only the frontend joins the shared integration network" "$(sv integration_members)" "frontend"
check "no forced CPU platform (native on Apple Silicon)" "$(sv no_platform_forced)" "True"
check "MariaDB and Redis images pinned by digest" "$(sv db_redis_pinned)" "True"
if [ "$(sv clamav_present)" = "True" ]; then
  check "ClamAV image pinned by digest" "$(sv clamav_pinned)" "True"
  check "ClamAV only on the isolated network plus its update network" "$(sv clamav_networks)" "internal,updates"
  scanner_svc="clamav"
else
  check "virus scanning deliberately disabled (no clamav service)" "$(sv scan_disabled)" "1"
  scanner_svc=""
fi
check "Mailpit image pinned by digest" "$(sv mailpit_pinned)" "True"
check "Mailpit web inbox on loopback only (SMTP not published)" "$(sv mailpit_bind)" "127.0.0.1:$mail_port>8025"
check "Mailpit on the isolated network plus its own inbox network" "$(sv mailpit_networks)" "internal,mailui"
check "nothing else joins the inbox network" "$(sv mailui_members)" "mailpit"
check "Mailpit runs read-only as an unprivileged user" "$(sv mailpit_read_only)" "True"

# --- Running stack ------------------------------------------------------------
for svc in db redis-cache redis-queue backend frontend $scanner_svc mailpit; do
  state="$(docker inspect -f '{{.State.Health.Status}}' "$(dc ps -q "$svc")" 2>/dev/null)"
  check "$svc is healthy" "$state" "healthy"
done
for svc in websocket queue-short queue-long scheduler; do
  state="$(docker inspect -f '{{.State.Status}}' "$(dc ps -q "$svc")" 2>/dev/null)"
  check "$svc is running" "$state" "running"
done
cfg_exit="$(docker inspect -f '{{.State.ExitCode}}' "$(dc ps -a -q configurator)" 2>/dev/null)"
check "configurator finished successfully" "$cfg_exit" "0"

check "frontend published on loopback only" "$(dc port frontend 8080 | cut -d: -f1)" "127.0.0.1"
for pair in db:3306 redis-cache:6379 redis-queue:6379 backend:8000 websocket:9000 mailpit:1025; do
  case "$(dc port "${pair%%:*}" "${pair#*:}" 2>/dev/null)" in
    ''|*:0) ok "${pair%%:*} port ${pair#*:} not published" ;;
    *) bad "${pair%%:*} port ${pair#*:} is published" ;;
  esac
done
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "http://127.0.0.1:$http_port/")"
case "$code" in
  000) bad "dashboard does not answer on http://127.0.0.1:$http_port" ;;
  *) ok "dashboard answers on http://127.0.0.1:$http_port (HTTP $code)" ;;
esac

if in_backend timeout 5 bash -c 'exec 3<>/dev/tcp/1.1.1.1/443' >/dev/null 2>&1; then
  bad "backend can reach the internet"
else
  ok "backend cannot reach the internet"
fi
if in_backend timeout 5 bash -c 'exec 3<>/dev/tcp/db/3306' >/dev/null 2>&1; then
  ok "backend can reach the database"
else
  bad "backend cannot reach the database"
fi
members="$(docker network inspect -f '{{range .Containers}}{{.Name}} {{end}}' sqf-integration 2>/dev/null)"
case "$members" in
  *frontend*) ok "frontend is attached to sqf-integration" ;;
  *) bad "frontend is not attached to sqf-integration" ;;
esac
check "app processes do not run as root" "$(in_backend id -u)" "1000"

# --- Versions -----------------------------------------------------------------
versions="$(in_backend env/bin/python -c '
import frappe, erpnext, hrms, recruitment_dashboard as r
print(frappe.__version__, erpnext.__version__, hrms.__version__, r.__version__)' 2>/dev/null)"
set -- $versions
check "Frappe version" "${1:-}" "15.130.0"
check "ERPNext version" "${2:-}" "15.128.0"
check "HRMS version" "${3:-}" "15.64.11"
# The image must run the app version in this checkout (dashboard-app).
app_version="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' ../dashboard-app/recruitment_dashboard/__init__.py)"
check "recruitment_dashboard version matches dashboard-app" "${4:-}" "$app_version"
check "apps registered in sites/apps.txt" \
  "$(in_backend sh -c 'sort sites/apps.txt | tr "\n" " "')" \
  "erpnext frappe hrms recruitment_dashboard "

# --- Upload-check dependencies and limits --------------------------------------
mime="$(in_backend env/bin/python -c 'import magic; print(magic.from_buffer(b"%PDF-1.4\n%fake\n", mime=True))' 2>/dev/null)"
check "libmagic detects file content (fake PDF header)" "$mime" "application/pdf"
want_body="$(grep -E '^CLIENT_MAX_BODY_SIZE=' .env | cut -d= -f2-)"
got_body="$(dc exec -T frontend sh -c 'grep -rhoE "client_max_body_size [^;]+" /etc/nginx/conf.d | head -n1' | sed 's/client_max_body_size //')"
check "nginx request-size limit matches .env" "$got_body" "$want_body"

# --- Virus scanner (phase 3, checkpoint 4) --------------------------------------
clam="$(in_backend env/bin/python -c 'from recruitment_dashboard.hiring import scanner; print(scanner.version().split("/")[0])' 2>/dev/null)"
check "backend reaches the virus scanner" "$clam" "ClamAV 1.5.5"

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
