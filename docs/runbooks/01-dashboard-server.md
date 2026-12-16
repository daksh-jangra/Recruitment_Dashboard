# 1. Dashboard server setup

Sets up the new dashboard server with the same Docker stack that was built
and tested on the laptop (`local-frappe/`), plus a small production file.

**Before you start**

- The new server is ready: Ubuntu 24.04, 4 GB memory, 2 processors, 60 GB
  disk, SSH key login with sudo, outgoing port 465 open.
- It is **not** one of the existing company servers (129 is the live website
  server; 171 is too small and shared).
- You have the repository on your laptop, on the `main` branch, up to date.
- The stack uses about 2 GB of memory when running (the virus scanner alone
  about 1 GB). Building the images the first time takes 15 to 30 minutes and
  about 10 GB of disk.

Commands marked **(laptop)** run on your own computer. All others run on the
dashboard server after you log in with SSH.

---

## Step 1. Log in to the server

**(laptop)**

```bash
ssh <SSH_USER>@<SERVER_IP>
```

**Check it worked:** you see a prompt on the server. Then run:

```bash
lsb_release -ds; free -h | awk '/Mem:/ {print $2}'; nproc; df -h / | awk 'NR==2 {print $4}'
```

You should see `Ubuntu 24.04...`, about `3.8Gi`, `2`, and about 55 GB or
more free. If not, stop: the server is not the one that was ordered.

## Step 2. Install updates and the basic tools

```bash
sudo apt-get update && sudo apt-get -y upgrade
```

```bash
sudo apt-get install -y ca-certificates curl git openssl python3 gnupg
```

**Check it worked:**

```bash
git --version && openssl version && python3 --version
```

Each prints a version number. If the upgrade asks to restart the server,
run `sudo reboot`, wait one minute, and log in again (step 1).

## Step 3. Install Docker

These are the commands from Docker's own guide for Ubuntu.

```bash
sudo install -m 0755 -d /etc/apt/keyrings
```

```bash
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
```

```bash
sudo chmod a+r /etc/apt/keyrings/docker.asc
```

```bash
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
```

```bash
sudo apt-get update && sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

Let your user run Docker without sudo, then log out and in again:

```bash
sudo usermod -aG docker "$USER" && exit
```

**(laptop)** log in again:

```bash
ssh <SSH_USER>@<SERVER_IP>
```

**Check it worked:**

```bash
docker run --rm hello-world && docker compose version
```

You see "Hello from Docker!" and a Compose version of 2.17 or later.

```bash
systemctl is-enabled docker
```

Prints `enabled` (Docker starts by itself after a restart).

## Step 4. Copy the project to the server

The server does not get a GitHub password or key. Instead, you copy the
project as one file (a "bundle").

**(laptop)** in the project folder:

```bash
git checkout main && git pull && git bundle create recruitment.bundle main
```

```bash
scp recruitment.bundle <SSH_USER>@<SERVER_IP>:~/
```

On the server:

```bash
sudo mkdir -p /opt/recruitment && sudo chown "$USER": /opt/recruitment
```

```bash
git clone --branch main ~/recruitment.bundle /opt/recruitment
```

**Check it worked:** the last change is the same on both sides.

```bash
git -C /opt/recruitment log -1 --oneline
```

**(laptop)**

```bash
git log -1 --oneline main
```

Both show the same short code and message. Then delete the bundle on the
laptop (`rm recruitment.bundle`).

## Step 5. Create the settings file with new secrets

This makes `local-frappe/.env` with brand new random passwords and secrets.
They are never shown on screen and never go into git.

```bash
cd /opt/recruitment/local-frappe && ./init-env.sh
```

**Check it worked:**

```bash
stat -c '%a' .env && git -C /opt/recruitment status --short local-frappe/.env
```

Prints `600` and nothing else (git ignores the file).

## Step 6. Change the settings for production

Replace the placeholders, then run each line:

```bash
sed -i 's/^FRAPPE_SITE_NAME=.*/FRAPPE_SITE_NAME=<DASHBOARD_HOST>/' .env
```

```bash
sed -i 's/^HIRING_CONTACT_EMAIL=.*/HIRING_CONTACT_EMAIL=<HR_CONTACT_EMAIL>/' .env
```

```bash
sed -i 's/^RECRUITMENT_INGEST_USER=.*/RECRUITMENT_INGEST_USER=<INGEST_USER_EMAIL>/' .env
```

Tell Docker to also use the production file you create in step 7:

```bash
echo 'COMPOSE_FILE=compose.yaml:compose.production.yaml' >> .env
```

**Check it worked:** this shows only the non-secret lines.

```bash
grep -E '^(FRAPPE_SITE_NAME|HIRING_CONTACT_EMAIL|RECRUITMENT_INGEST_USER|FRAPPE_HTTP_PORT|COMPOSE_FILE)=' .env
```

You see your real values, `FRAPPE_HTTP_PORT=8090` and the `COMPOSE_FILE`
line. Never `cat` the whole file: it would print the secrets.

`HIRING_TEST_PASSWORD` stays in the file but is not used on the server (no
test accounts are made there).

## Step 7. Create the production file

The laptop stack is made for testing. On the server four things must be
different, and this small file does exactly that and nothing else:

1. The app server and the three background workers may connect out to the
   internet. On the laptop they cannot. They need this to send email to
   mail.seqfast.com on port 465.
2. The fake mailbox (Mailpit) does not start.
3. The dashboard's own web server trusts the server's HTTPS web server
   (guide 2) for "this came over HTTPS" and for the visitor's real IP
   address. This is needed for the audit log IP and the rate limits.
4. The network between them gets a fixed address range, so step 3 can name
   it.

```bash
cat > compose.production.yaml <<'EOF'
# Production changes on top of compose.yaml (dashboard server only).
# See docs/runbooks/01-dashboard-server.md, step 7.
services:
  backend:
    networks: [internal, outbound]
  queue-short:
    networks: [internal, outbound]
  queue-long:
    networks: [internal, outbound]
  scheduler:
    networks: [internal, outbound]
  frontend:
    # Only the trusted edge network and the internal one. The laptop-only
    # "integration" network must be dropped: through it, requests from
    # 127.0.0.1:8090 arrive from an untrusted address and the visitor's real
    # IP is lost (found on server 171, 2026-12-16).
    networks: !override [edge, internal]
    environment:
      TRUST_UPSTREAM_FORWARDED_PROTO: "on"
      UPSTREAM_REAL_IP_ADDRESS: 172.30.250.0/24
  mailpit:
    profiles: ["local-only"]

networks:
  # Outgoing connections (email) for the app server and workers.
  outbound:
  # The only way in: the server's HTTPS web server reaches the frontend here.
  edge:
    ipam:
      config:
        - subnet: 172.30.250.0/24
EOF
```

**Check it worked:**

```bash
docker compose config --services | sort | tr '\n' ' '
```

The list has `backend`, `frontend` and the others, but **not** `mailpit`
(and not `clamav` while virus scanning is turned off).

Check the visitor's real IP reaches the dashboard once it is running (step 9):

```bash
curl -s -o /dev/null -H "Host: $FRAPPE_SITE_NAME" -H "X-Forwarded-For: 203.0.113.7" http://127.0.0.1:8090/login && docker compose logs --tail 2 frontend | grep 203.0.113.7
```

Shows a log line starting with `203.0.113.7`. If it shows `172.x.x.x`
instead, the `networks: !override` line above is missing.

TODO(verify) on the first server: if `172.30.250.0/24` is already used by the
hosting company's network (`ip route` shows it), pick another private range
and change both lines.

## Step 8. Build the images

This downloads the official Frappe build files (checked against a fixed
version) and builds the images. It takes 15 to 30 minutes.

```bash
./build.sh
```

**Check it worked:** the last line says
`Done. Start the stack with: docker compose up -d --wait`. Then:

```bash
docker image ls | grep sqf-frappe
```

Shows `sqf-frappe-app` and `sqf-frappe-layered`, both `v15.130.0...`.

## Step 9. Start the stack

```bash
docker compose up -d --wait
```

The virus scanner can take up to 5 minutes the first time.

**Check it worked:**

```bash
docker compose ps --format 'table {{.Service}}\t{{.Status}}'
```

`db`, `redis-cache`, `redis-queue`, `backend`, `frontend` and `clamav` say
`healthy`; `websocket`, `queue-short`, `queue-long` and `scheduler` say `Up`.
`mailpit` is not listed.

## Step 10. Create the dashboard site

This creates the site with ERPNext, HRMS and our app. It reads the passwords
from `.env` without showing them. It takes several minutes.

```bash
set -a; . ./.env; set +a
```

```bash
docker compose exec -T -e DB_ROOT_PASSWORD -e FRAPPE_ADMIN_PASSWORD -e FRAPPE_SITE_NAME backend bash -c 'bench new-site "$FRAPPE_SITE_NAME" --mariadb-user-host-login-scope=% --db-root-password "$DB_ROOT_PASSWORD" --admin-password "$FRAPPE_ADMIN_PASSWORD" --install-app erpnext --install-app hrms --install-app recruitment_dashboard --set-default'
```

**Check it worked:**

```bash
docker compose exec -T backend bench --site "$FRAPPE_SITE_NAME" list-apps
```

Lists `frappe`, `erpnext`, `hrms` and `recruitment_dashboard`.

## Step 11. Configure the site (real company, no fake data)

**Do not run `setup-site.sh` on the server.** It is for the laptop: it makes
a fake company, fake HR accounts with a shared password, 60 fake applicants
and email to the fake mailbox.

Instead, these commands run only the safe parts of the same setup script:
company, public HRMS job form off, the website's delivery account, one Job
Opening per post (same IDs as the form), the four HR roles, self sign-up off,
and interview rounds.

Check the company name and short code in the commands before you run them
(`COMPANY` and `ABBR`).

```bash
docker compose cp seed/setup_site.py backend:/tmp/setup_site.py
```

```bash
SQF_POSITIONS_JSON="$(cat seed/positions.json)"; export SQF_POSITIONS_JSON
```

```bash
docker compose exec -T -e FRAPPE_SITE_NAME -e RECRUITMENT_INGEST_USER -e SQF_POSITIONS_JSON backend env/bin/python - <<'EOF'
import os, sys
sys.path.insert(0, "/tmp")
import frappe
import setup_site as s

s.COMPANY = "Sequoia Fitness and Sports Technology"
s.ABBR = "SQF"

os.chdir("/home/frappe/frappe-bench/sites")
frappe.init(site=s.SITE, sites_path=".")
frappe.connect()
try:
    s.complete_setup_wizard()
    s.disable_public_job_application_form()
    s.ensure_role()
    s.ensure_ingest_user()
    s.ensure_job_openings()
    s.ensure_hiring_screen()
    s.ensure_interview_rounds()
    frappe.db.commit()
finally:
    frappe.destroy()
EOF
```

```bash
docker compose exec -T backend rm /tmp/setup_site.py
```

**Check it worked:** the output has lines like
`setup wizard: completed`, `ingest user: Website User with only Recruitment Ingest, no password, no API key`,
`job openings: 64 created, 0 retitled, 64 of 64 present` and
`HR roles: Hiring Admin, Hiring Manager, Hiring Interviewer, Hiring Auditor`.
There is no line about fake users or fake applicants. (The wizard line ends
with the words "with fake company" because the message was written for the
laptop. The company it made has the real name you set in `COMPANY`.)

Known small issue: each Job Opening's description ends with
"(fake local data)". This text is only seen in Desk, never by HR or
applicants. A developer can change it later.

## Step 12. Turn on the production settings

Set the web address used in email links, then run `migrate`. Migrate switches
on the two-step sign-in, the lock-out after 5 wrong tries, the 8-hour
session, the Sequoia sign-in page and the other app settings.

```bash
docker compose exec -T backend bench --site "$FRAPPE_SITE_NAME" set-config host_name "https://$FRAPPE_SITE_NAME"
```

```bash
docker compose exec -T backend bench --site "$FRAPPE_SITE_NAME" migrate
```

```bash
docker compose exec -T backend bench --site "$FRAPPE_SITE_NAME" enable-scheduler
```

**Check it worked:**

```bash
docker compose exec -T backend bench --site "$FRAPPE_SITE_NAME" execute frappe.db.get_single_value --args "['System Settings', 'allow_consecutive_login_attempts']"
```

Prints `4` (locked after 5 wrong tries). If it prints `0`, the lock-out is
off: run `migrate` again and check again.

```bash
docker compose exec -T backend bench --site "$FRAPPE_SITE_NAME" doctor
```

Says the scheduler is enabled for the site and lists the workers.

## Step 13. Check the stack on the server

```bash
docker compose exec -T backend env/bin/python -c 'import frappe, erpnext, hrms, recruitment_dashboard as r; print(frappe.__version__, erpnext.__version__, hrms.__version__, r.__version__)'
```

**Check it worked:** `15.130.0 15.128.0 15.64.11 0.3.19`.

```bash
docker compose exec -T backend env/bin/python -c 'from recruitment_dashboard.hiring import scanner; print(scanner.version())'
```

**Check it worked:** starts with `ClamAV 1.5.5`.

```bash
docker compose exec -T backend env/bin/python -c 'import magic; print(magic.from_buffer(b"%PDF-1.4\n", mime=True))'
```

**Check it worked:** `application/pdf`.

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8090/login
```

**Check it worked:** `200`.

The laptop check script `verify.sh` expects the fake mailbox and a stack
with no internet, so several of its checks fail on purpose on the server. Use
the checks in this guide instead.

Finally, clear the secrets from this terminal:

```bash
unset DB_ROOT_PASSWORD FRAPPE_ADMIN_PASSWORD RECRUITMENT_INGEST_HMAC_SECRET HIRING_TEST_PASSWORD SQF_POSITIONS_JSON
```

## Step 14. Firewall: only SSH, 80 and 443

Two firewalls: the hosting company's (in its control panel) and the server's
own (`ufw`). Set both.

**Hosting company's firewall** (control panel; menu names differ): allow
incoming TCP 22, 80 and 443 only. Allow all outgoing.

**Server firewall.** Allow SSH first, so you do not lock yourself out:

```bash
sudo ufw default deny incoming && sudo ufw default allow outgoing
```

```bash
sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp
```

```bash
sudo ufw enable
```

**Check it worked:**

```bash
sudo ufw status verbose
```

Shows `deny (incoming)` and only `22/tcp (OpenSSH)`, `80/tcp` and `443/tcp`.

```bash
sudo ss -tlnp | awk 'NR>1 {print $4}' | sort -u
```

Only `0.0.0.0:22` / `[::]:22` and `127.0.0.1:8090` (plus `:80` and `:443`
after guide 2) listen. **Nothing** on 3306 (database) or 6379 (Redis).

**(laptop)** from outside, the database and Redis must not answer:

```bash
nc -vz -w 5 <SERVER_IP> 3306; nc -vz -w 5 <SERVER_IP> 6379; nc -vz -w 5 <SERVER_IP> 8090
```

All three fail ("timed out" or "refused").

Important: Docker can open ports past `ufw`. This is safe here only because
the stack publishes one port, and only on `127.0.0.1`. Never change the
`127.0.0.1:` part of the `ports:` line in `compose.yaml`, and never publish
the database or Redis.

## Step 15. Check email can leave the server

The app needs outgoing port 465 to mail.seqfast.com.

```bash
timeout 5 bash -c 'exec 3<>/dev/tcp/mail.seqfast.com/465' && echo "port 465 open"
```

```bash
docker compose exec -T backend timeout 5 bash -c 'exec 3<>/dev/tcp/mail.seqfast.com/465' && echo "port 465 open from the app"
```

**Check it worked:** both print `port 465 open...`. If the first fails, ask
the hosting company to open outgoing port 465. If only the second fails,
check step 7.

## Step 16. Check it all comes back after a restart

```bash
sudo reboot
```

Wait two minutes. **(laptop)** log in again, then:

```bash
cd /opt/recruitment/local-frappe && docker compose ps --format 'table {{.Service}}\t{{.Status}}'
```

**Check it worked:** same as step 9, all healthy or Up.

---

## Next

- Guide 2: web address and HTTPS.
- Guide 6: email. Nobody can sign in before email works (sign-in needs a code
  by email).

## Updating the dashboard later

Always take a backup first (guide 7), and write down the version that is
running now, in case you need to go back (guide 9, part C2):

```bash
git -C /opt/recruitment log -1 --oneline
```

Then:

**(laptop)**

```bash
git checkout main && git pull && git bundle create recruitment.bundle main && scp recruitment.bundle <SSH_USER>@<SERVER_IP>:~/
```

On the server:

```bash
cd /opt/recruitment && git pull ~/recruitment.bundle main && cd local-frappe && ./build.sh && docker compose up -d --wait
```

```bash
docker compose exec -T backend bench --site "$(grep '^FRAPPE_SITE_NAME=' .env | cut -d= -f2-)" migrate
```

Check with step 12's lock-out check and step 13. The dashboard must always be
updated before the form plugin when both change.
