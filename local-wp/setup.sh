#!/bin/sh
# Builds and starts the local stack, then installs WordPress once.
# Safe to run again: an existing install is left alone.
set -eu
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  echo "local-wp/.env is missing. Run ./init-env.sh first." >&2
  exit 1
fi

docker compose up -d --build --wait

docker compose exec -T -u www-data wordpress sh -eu -c '
  if wp core is-installed 2>/dev/null; then
    echo "WordPress is already installed."
  else
    wp core install \
      --url="$WP_HOME" \
      --title="$WP_SITE_TITLE" \
      --admin_user="$WP_ADMIN_USER" \
      --admin_password="$WP_ADMIN_PASSWORD" \
      --admin_email="$WP_ADMIN_EMAIL" \
      --skip-email
    wp option update timezone_string "Asia/Kolkata"
    wp option update blog_public 0
  fi
  echo "WordPress $(wp core version) on PHP $(php -r "echo PHP_VERSION;")"
'

echo "Site: $(grep -E "^WP_HOME=" .env | cut -d= -f2-)"
echo "Admin username and password are in local-wp/.env."
