# 8. Monitoring

What to check, how often, and what to do when the failed-delivery alert
email arrives.

**Before you start:** guides 1 to 7 are done.

On the dashboard server, start every check from the dashboard folder:

```bash
cd /opt/recruitment/local-frappe && export FRAPPE_SITE_NAME="$(grep '^FRAPPE_SITE_NAME=' .env | cut -d= -f2-)"
```

---

## The failed-delivery alert email

When the form cannot deliver an application to the dashboard, WordPress
emails `<ALERT_EMAIL>` (the `SQF_DELIVERY_ALERT_EMAIL` setting, guide 3,
step 4). The email has only the reference number and a short reason code,
never the applicant's details. If the setting is missing, it goes to the
website's admin email address instead.

An application is marked failed:

- at once, if the dashboard refuses it (codes 400, 409, 413, 415, 422); or
- after about 45 hours of retries (15 tries), if the dashboard could not be
  reached or kept answering with a temporary error (401, 429, 5xx, network
  errors).

The application is not lost: it stays on the website, in the private
outbox, for 30 days after failing.

### What to do when the alert arrives

1. Sign in to wp-admin, open **Tools > Application delivery**. Find the
   reference. Read the error code.
2. Fix the cause, using this table:

| Code | Meaning | What to do |
|---|---|---|
| 401 | Signature refused | The two copies of the signing secret differ, or the website server's clock is wrong. Check guide 4, step 3 |
| 413 | Too large | Should not happen with the current limits. Tell a developer |
| 415 | A file type or content was refused | The applicant's file was not a real PDF/JPEG/PNG. HR may contact the applicant |
| 422 | Job Opening missing or closed on the dashboard | Open (or create) the Job Opening with that post ID in Desk, then resend |
| 400 / 409 | Data refused | Tell a developer; do not resend more than once |
| network / 5xx | Dashboard down or unreachable | Check "Dashboard is up" below |

3. Press **Resend** next to the reference.

**Check it worked:** the reference disappears from the list within a minute,
and the application is under **New** on the HR screen.

### Test the alert once (staging or before go-live, fake data)

1. In Desk (`https://<DASHBOARD_HOST>/app/job-opening`), open one Job Opening,
   for example `yoga-teacher`, set **Status** to **Closed**, save.
2. Send a fake application for "Yoga Teacher" on the form (guide 3, step 9).
3. Within 5 minutes, `<ALERT_EMAIL>` gets the alert with the reference and
   a reason code, and **Tools > Application delivery** shows it as failed
   with code `422`.
4. Set the Job Opening back to **Open**, then press **Resend** in **Tools >
   Application delivery**.
5. Delete the fake application (guide 3, step 9, point 5).

**Check it worked:** the alert arrived (check spam too), and the resend
delivered the application. If no alert arrived, WordPress cannot send email
from the website server: ask the website's administrator.

---

## Daily (2 minutes)

### Dashboard is up

**(laptop)**

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://<DASHBOARD_HOST>/login
```

**Check it worked:** `200`.

### Nothing waiting on the website

In wp-admin, **Tools > Application delivery**.

**Check it worked:** no failed applications, and nothing waiting longer than
an hour.

### Last night's backup

```bash
sudo tail -n 1 /var/log/sqf-backup.log
```

**Check it worked:** `Backup OK` with today's date.

---

## Weekly (10 minutes)

### All containers healthy

```bash
docker compose ps --format 'table {{.Service}}\t{{.Status}}'
```

**Check it worked:** `db`, `redis-cache`, `redis-queue`, `backend`,
`frontend` and `clamav` say `healthy`; the others say `Up`.

### Background jobs running

The scheduler runs the emails, interview reminders, virus scans and the
nightly clearing of old data.

```bash
docker compose exec -T backend bench --site "$FRAPPE_SITE_NAME" doctor
```

**Check it worked:** says the scheduler is enabled and shows workers online.

### Emails not failing, and today's count

```bash
docker compose exec -T -e FRAPPE_SITE_NAME backend env/bin/python - <<'EOF'
import os
os.chdir("/home/frappe/frappe-bench/sites")
import frappe
from frappe.utils import today
frappe.init(site=os.environ["FRAPPE_SITE_NAME"], sites_path=".")
frappe.connect()
try:
    print("emails today:", frappe.db.count("Email Queue", {"creation": [">=", today()]}))
    print("emails in error:", frappe.db.count("Email Queue", {"status": "Error"}))
    print("errors logged this week:", frappe.db.count("Error Log", {"creation": [">=", frappe.utils.add_days(today(), -7)]}))
finally:
    frappe.destroy()
EOF
```

**Check it worked:** "emails today" is well below 500 (the mail server's
daily limit; one email to several people may count once here, so keep a
margin). "emails in error" is `0`. "errors logged this week" is `0` or
small. If not, the Administrator can read them in Desk:
`https://<DASHBOARD_HOST>/app/email-queue` and `/app/error-log`.

### Disk and memory

```bash
df -h / | awk 'NR==2 {print "disk used:", $5}'; free -h | awk '/Mem:/ {print "memory available:", $7}'
```

**Check it worked:** disk under 80 % used; memory available above about
500 MB.

### Virus database up to date

```bash
docker compose logs --since 48h clamav | grep -i -E 'daily\.(cld|cvd).*(updated|up-to-date)' | tail -n 1
```

**Check it worked:** one line from the last two days.

---

## Monthly

### Certificate

```bash
sudo certbot certificates | grep -E 'Domains|Expiry'
```

**Check it worked:** expiry more than 30 days away (it renews by itself about
30 days before). If it is less than 20 days away, renewal is failing: run
`sudo certbot renew --dry-run` and read the error. Let's Encrypt also emails
`<CERT_EMAIL>` before a certificate expires.

### Firewall unchanged

```bash
sudo ufw status | head -n 8 && sudo ss -tlnp | awk 'NR>1 {print $4}' | sort -u
```

**Check it worked:** same as guide 1, step 14.

### Lock-out still on

```bash
docker compose exec -T backend bench --site "$FRAPPE_SITE_NAME" execute frappe.db.get_single_value --args "['System Settings', 'allow_consecutive_login_attempts']"
```

**Check it worked:** `4`.

### HR accounts

An HR Admin opens **Settings > HR team** on the HR screen.

**Check it worked:** only current staff are active; every account has the
email code required; nobody is locked who should not be.
