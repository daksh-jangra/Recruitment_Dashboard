# Local Frappe HR dashboard (Phase 2, checkpoint 1)

A local Frappe + ERPNext + HRMS stack with our `recruitment_dashboard` app,
running beside the local WordPress stack in `../local-wp`. **Local development
and fake data only.** Nothing here touches any server.

## Pinned versions

| Part | Version | Where pinned |
|---|---|---|
| Frappe framework | v15.130.0 | `compose.yaml` (official `frappe/base` and `frappe/build` images by digest) |
| ERPNext | v15.128.0 | `apps.json` |
| HRMS | v15.64.11 | `apps.json` |
| Build method | official [frappe_docker](https://github.com/frappe/frappe_docker) v4.3.1, commit `4f015457e258` | `build.sh` (checked after download) |
| Python / Node / Debian | 3.11 / 22 / bookworm | inside the official v15 images |
| MariaDB | 11.8.10 (official frappe_docker default, `innodb-snapshot-isolation=OFF`) | `compose.yaml` by digest |
| Redis | 8.6.8-alpine | `compose.yaml` by digest |

Why this set (updated 2026-12-07, hardening review): the newest v15 release of
each. Frappe v15.130.0 (2026-12-04) is newer than the official
`frappe/erpnext:v15.128.0` image, so there is no official image with exactly
this pair; patch releases within v15 are made to work together, and every test
suite was run on it. HRMS v15.64.11 supports any Frappe/ERPNext 15.x.

To change a version, update `compose.yaml`, `apps.json`, the version checks in
`verify.sh` and this table together, then rebuild.

## Requirements

Docker Desktop with Compose v2 (2.17 or later for `additional_contexts`),
`git`, `openssl`, `python3`, `curl`. About 10 GB of free disk space for the
first build.

## Start

From the project root:

```sh
local-frappe/init-env.sh   # once: creates local-frappe/.env with random secrets
local-frappe/build.sh      # builds the images (15-30 minutes the first time)
```

```sh
cd local-frappe && docker compose up -d --wait
```

Then create and configure the HR site (several minutes the first time; safe
to re-run):

```sh
local-frappe/setup-site.sh
```

It installs ERPNext, HRMS and recruitment_dashboard on `hr.localhost`, completes
the setup wizard with a fake company, switches off HRMS's public
`/job_application` form, creates the least-privilege ingest role and user, and
creates one Job Opening per plugin post, named by post ID (from
`seed/positions.json`). To refresh that list after the plugin's positions
change (local WordPress must be running):

```sh
cd local-wp && docker compose exec -T wordpress php < ../local-frappe/seed/export_positions.php > ../local-frappe/seed/positions.json
```

Sign in at <http://127.0.0.1:8090> as `Administrator` with
`FRAPPE_ADMIN_PASSWORD` from `local-frappe/.env`.

## Ingest end-to-end and security tests

```sh
python3 local-frappe/tests/test_ingest_e2e.py
```

Sends real signed requests in the plugin's outbox format (`sqf-outbox-v1`,
built by `ops/build_ingest_example.py`) with fake data, and checks the
database, private files, permissions, parallel duplicates, rollback, size
limits, logs and secrets (77 checks). Each test states the required behaviour;
a FAIL is a defect. It changes some System Settings during the rollback test
and puts them back afterwards. Results and explanations:
`docs/phase2_checkpoint3_report.md` (earlier: `docs/phase2_checkpoint2_report.md`).

## Security and version checks

```sh
local-frappe/verify.sh
```

Exit code 0 means every check passed. It checks that:

- `.env` is gitignored, untracked, mode 600, and none of its passwords appear
  in any repository file;
- only the nginx frontend publishes a port, bound to 127.0.0.1, and it is not
  8080 (local WordPress);
- MariaDB, Redis, the app server, socket server and workers are only on a
  network with no outside access, and the app server really cannot reach the
  internet;
- only the frontend is on the shared `sqf-integration` network;
- MariaDB and Redis images are pinned by digest and no CPU platform is forced;
- every service is healthy and the configurator finished successfully;
- the installed Frappe, ERPNext, HRMS and recruitment_dashboard versions
  match the pins, and all four apps are registered;
- libmagic works (needed for upload content checks) and nginx's request-size
  limit matches `.env`.

The offline unit tests for the app (no site needed):

```sh
python3 -m unittest discover -s dashboard-app/tests -v
```

## Layout

| Path | Purpose |
|---|---|
| `compose.yaml` | All services, networks and named volumes; version pins |
| `apps.json` | ERPNext and HRMS release tags for the official layered build |
| `image/Dockerfile` | Adds `recruitment_dashboard` and libmagic on top of the layered image |
| `build.sh` | Fetches the official build files (commit-checked) and builds both images |
| `setup-site.sh` | Creates and configures the local HR site |
| `seed/` | Site configuration script, positions export and `positions.json` |
| `tests/test_ingest_e2e.py` | Ingest end-to-end and security tests |
| `init-env.sh` | Creates `.env` from `.env.example` with random secrets |
| `verify.sh` | Security and version checks |
| `.build/` | Gitignored; the downloaded official frappe_docker files |

## Services and networks

| Service | Role | Networks |
|---|---|---|
| `frontend` | nginx; the only way in | `internal`, `edge` (loopback port), `sqf-integration` (alias `frappe`) |
| `backend` | Frappe app server (gunicorn) | `internal` |
| `websocket` | real-time updates | `internal` |
| `queue-short`, `queue-long`, `scheduler` | background jobs | `internal` |
| `configurator` | writes shared settings at start, then exits | `internal` |
| `db` | MariaDB | `internal` |
| `redis-cache`, `redis-queue` | Redis | `internal` |

`internal` is a Docker network with no outside access. Outgoing email from
Frappe therefore cannot be sent locally, which is intended for fake data.

`sqf-integration` is created by this stack. In checkpoint 3 the WordPress
container will join it (an override file in `local-wp/`) and reach the
dashboard at `http://frappe:8080`. No internal port is published for this.

## Useful commands

Run from `local-frappe/`:

```sh
docker compose ps                                  # status
docker compose logs -f backend                     # app server log
docker compose exec backend bench --help           # bench inside the stack
docker compose down                                # stop, keep data
docker compose down -v                             # stop and delete all local data
```

## Known limitations

- The images are built for this computer's CPU (Apple Silicon here). The
  production build is a separate decision for go-live.
- Gunicorn sizing is for a laptop, not production.
- `TODO(verify)`: MariaDB 11.8 is the official frappe_docker default for all
  versions; Frappe's own v15 install guide lists older minimum versions. It is
  exercised for real in checkpoint 2.
