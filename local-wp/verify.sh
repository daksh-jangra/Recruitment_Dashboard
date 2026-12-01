#!/bin/sh
# Checks that the running local stack matches the live versions and is set up
# safely. Read-only apart from one temporary probe file, which it removes.
# Usage: local-wp/verify.sh   (exit code 0 = all checks passed)
set -u
cd "$(dirname "$0")"

pass=0
fail=0
ok()  { pass=$((pass + 1)); printf 'PASS  %s\n' "$1"; }
bad() { fail=$((fail + 1)); printf 'FAIL  %s\n' "$1"; }
check() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (expected '$3', got '$2')"; fi; }

dc() { docker compose "$@"; }
in_wp() { dc exec -T wordpress "$@"; }

# --- Secrets and config -----------------------------------------------------
if git -C .. check-ignore -q local-wp/.env; then ok ".env is gitignored"; else bad ".env is not gitignored"; fi
if [ -n "$(git -C .. ls-files local-wp/.env)" ]; then bad ".env is tracked by git"; else ok ".env is not tracked by git"; fi
perm="$(stat -f '%Lp' .env 2>/dev/null || stat -c '%a' .env)"
check ".env permissions" "$perm" "600"

leaks=0
while IFS='=' read -r key value; do
  case "$key" in *PASSWORD|*_KEY|*_SALT) ;; *) continue ;; esac
  [ "${#value}" -ge 16 ] || continue
  if grep -rIlF --exclude=.env --exclude-dir=.git -- "$value" .. >/dev/null 2>&1; then
    leaks=$((leaks + 1)); printf '      secret from %s found in a repository file\n' "$key"
  fi
done < .env
check "no .env secret appears in any repository file" "$leaks" "0"

# --- Versions match live ----------------------------------------------------
check "PHP version (live: 8.0.15)" "$(in_wp php -r 'echo PHP_VERSION;')" "8.0.15"
check "WordPress version (live: 6.8.5)" "$(in_wp wp --allow-root core version 2>/dev/null)" "6.8.5"

# --- Limits as seen by the web server (Apache mod_php), not just the CLI ------
probe="probe-$(openssl rand -hex 8).php"
in_wp sh -c "printf '%s' '<?php foreach ([\"upload_max_filesize\",\"post_max_size\",\"max_file_uploads\",\"memory_limit\",\"display_errors\",\"expose_php\"] as \$k) echo \$k, \"=\", ini_get(\$k), \"\\n\"; echo \"sapi=\", PHP_SAPI, \"\\n\";' > /var/www/html/$probe"
web_ini="$(in_wp curl -fsS "http://localhost/$probe")"
in_wp rm -f "/var/www/html/$probe"
val() { printf '%s\n' "$web_ini" | sed -n "s/^$1=//p"; }
want() { grep -E "^$1=" .env | cut -d= -f2-; }
check "web PHP runs as Apache module" "$(val sapi)" "apache2handler"
check "web upload_max_filesize matches .env" "$(val upload_max_filesize)" "$(want PHP_UPLOAD_MAX_FILESIZE)"
check "web post_max_size matches .env" "$(val post_max_size)" "$(want PHP_POST_MAX_SIZE)"
check "web max_file_uploads matches .env" "$(val max_file_uploads)" "$(want PHP_MAX_FILE_UPLOADS)"
check "web display_errors is off" "$(val display_errors)" ""
check "web expose_php is off" "$(val expose_php)" ""

# --- Network exposure -------------------------------------------------------
check "WordPress published on loopback only" "$(dc port wordpress 80 | cut -d: -f1)" "127.0.0.1"
# `docker compose port` prints ":0" (or nothing) when no host port is bound.
case "$(dc port db 3306 2>/dev/null)" in
  ''|*:0) ok "database port not published" ;;
  *) bad "database port is published" ;;
esac

# --- Files that must not be web-readable --------------------------------------
base="http://localhost"
status() { in_wp curl -s -o /dev/null -w '%{http_code}' "$base$1"; }
body_cfg="$(in_wp curl -s "$base/wp-config.php")"
check "wp-config.php returns no content" "$body_cfg" ""
check "debug log not under web root" "$(status /wp-content/debug.log)" "404"
check "outbox not reachable over HTTP" "$(status /var/sqf-outbox/)" "404"

# --- Private outbox ---------------------------------------------------------
check "outbox owner and mode" "$(in_wp stat -c '%U %a' /var/sqf-outbox)" "www-data 700"
case "$(in_wp realpath /var/sqf-outbox)" in
  /var/www/html*) bad "outbox is inside the web root" ;;
  *) ok "outbox is outside the web root" ;;
esac
if in_wp su -s /bin/sh www-data -c 'test -w /var/www/html/wp-includes'; then
  bad "web server can write to WordPress core"
else
  ok "web server cannot write to WordPress core"
fi

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
