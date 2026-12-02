# Local WordPress (checkpoint 2)

A local copy of the seqfast.com web stack for building and testing the
application-form plugin. **Local development and fake data only.** Nothing
here touches the live site.

| Component | Local | Live (checked 2026-12-01) |
|---|---|---|
| PHP | 8.0.15, Apache module (`php:8.0.15-apache`) | 8.0.15, Apache module (`libapache2-mod-php8.0`) |
| Web server | Apache 2.4 (Debian 11) | Apache 2.4.29 (Ubuntu 18.04) |
| WordPress | 6.8.5 (SHA-1 checked) | 6.8.5 |
| Database | MariaDB 10.11 | Not checked — `TODO(verify)` |
| PHP upload limits | From `.env`; default 12M per file, 25M per request, 20 files (live post_max_size is 12M; to be raised to 25M before go-live) | `upload_max_filesize` 12M, `post_max_size` 12M, `max_file_uploads` 20 |
| Theme | WordPress default | Divi 4.0.4 + Divi Child Theme 1.0.2 (not yet added locally) |

## Requirements

Docker Desktop with Compose v2, `openssl`, and `git`.

## Start

From the project root:

```sh
local-wp/init-env.sh   # once: creates local-wp/.env with random secrets
local-wp/setup.sh      # builds, starts, installs WordPress (safe to re-run)
```

Then open <http://localhost:8080>. The admin username and password are in
`local-wp/.env` (`WP_ADMIN_USER`, `WP_ADMIN_PASSWORD`); sign in at
<http://localhost:8080/wp-admin/>.

## Security and version checks

```sh
local-wp/verify.sh
```

Exit code 0 means every check passed. It checks that:

- `.env` is gitignored, untracked, mode 600, and none of its passwords, keys
  or salts appear in any repository file;
- PHP and WordPress versions match live, and the **web** PHP (Apache module,
  not just the CLI) has the upload limits from `.env`, with `display_errors`
  and `expose_php` off;
- the site listens on 127.0.0.1 only and the database port is not published;
- `wp-config.php` returns no content over HTTP, and the debug log and outbox
  are not reachable over HTTP;
- the private outbox `/var/sqf-outbox` is outside the web root, owned by
  `www-data`, mode 700;
- the web server cannot write to WordPress core files.

## Connecting to the local HR dashboard

By default the plugin sends nothing: applications wait in the local outbox.
To send them to the local Frappe dashboard (`local-frappe/`), start the
dashboard first, then from the project root:

```sh
local-wp/connect-dashboard.sh
```

This joins the WordPress container to the `sqf-integration` Docker network
(`compose.dashboard.yaml`; no new ports are published) and writes four lines
into the gitignored `local-wp/.env`: `COMPOSE_FILE`, the dashboard URL
(`http://frappe:8080/...`, reachable only on that private Docker network), the
signing secret copied from `local-frappe/.env`, and `SQF_INGEST_ALLOW_HTTP=1`
(allowed **locally only**; a real server must use `https://`). Undo it with
`local-wp/connect-dashboard.sh --undo`.

WP-Cron does not run on its own in this container, so trigger delivery by
hand:

```sh
cd local-wp && docker compose exec -u www-data wordpress wp cron event run --due-now
```

The **Tools → Application delivery** page in wp-admin shows waiting and failed
applications.

The end-to-end test of the whole path (form → outbox → dashboard, including a
resubmitted form, a lost reply and dashboard downtime) is, from the project
root:

```sh
python3 e2e/test_wp_to_dashboard.py
```

It resets local WordPress test state and briefly stops parts of the local
dashboard (always starting them again). Takes about 3 minutes.

## Layout

| Path | Purpose |
|---|---|
| `compose.yaml` | `db` (MariaDB) and `wordpress` services; named volumes for data, uploads, outbox, and logs |
| `compose.dashboard.yaml` | Optional: joins `wordpress` to the `sqf-integration` network (used by `connect-dashboard.sh`) |
| `connect-dashboard.sh` | Connects to / disconnects from the local HR dashboard |
| `Dockerfile` | PHP 8.0.15 + Apache, WordPress 6.8.5 and WP-CLI 2.12.0 pinned by checksum |
| `wp-config.php` | Reads every setting and secret from environment variables (including the dashboard URL and signing secret); no secrets in the file |
| `php-local.ini` | Upload/runtime limits, taken from `.env` |
| `.env.example` | Template for `.env` (gitignored) |
| `../wp-plugin/sqf-application-form/` | The plugin, mounted read-only as `wp-content/plugins/sqf-application-form` |
| `../wp-plugin/tests/` | Tests, mounted read-only at `/opt/sqf-tests` (outside the web root) |
| `themes/` | Gitignored; for Divi files once supplied |

## Useful commands

Run from `local-wp/`:

```sh
docker compose exec -u www-data wordpress wp plugin list   # WP-CLI
docker compose logs -f wordpress                            # Apache/PHP log
docker compose exec wordpress tail -f /var/log/wordpress/debug.log
docker compose down                                         # stop, keep data
docker compose down -v                                      # stop and delete all local data
```

## Known differences from live

- The base OS is Debian 11, not Ubuntu 18.04. PHP's patch version matches;
  system libraries (for example image libraries used by GD) differ.
- The PHP extension list follows WordPress's recommendations, not the live
  server's list — `TODO(verify)`.
- The database engine/version is assumed.
- No Divi yet; the form's styling will be checked against Divi once the theme
  files are added under `themes/`.
- No mail server; WordPress emails are not sent locally.

## Troubleshooting

**"The 'sqf-application-form' plugin could not be found" after switching git
branches.** Docker Desktop keeps pointing at the plugin and test folders as
they were before the switch, so they look empty inside the container.
Recreate the WordPress container (the database and outbox are kept):

```bash
cd local-wp && docker compose up -d --force-recreate --wait wordpress
```
