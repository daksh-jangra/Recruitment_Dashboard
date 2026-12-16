# Deployment runbooks: recruitment dashboard

Written 2026-12-10 (phase 4, checkpoint 5). Dashboard app 0.3.19, form
plugin 0.6.0.

**Start with [10-as-built.md](10-as-built.md)** (2026-12-16): what was
actually built and is running today (dashboard 0.3.20 and the form on the
dashboard server, shown inside the careers page on seqfast.com), how to
update it, how to put it back, and what is still open. Where it differs from
the guides below, guide 10 is right.

These guides take the HR dashboard and the application form live. Each step
has the exact commands and a "Check it worked" line. Do the steps in order.
If a check fails, stop and fix it before going on.

Production is still **NO-GO** until every gate in `docs/go_no_go.md` passes.
Use fake data only until the HR acceptance test has passed on the server.

## The guides, in the order you use them

| # | Guide | What it does |
|---|---|---|
| 1 | [01-dashboard-server.md](01-dashboard-server.md) | New server, Docker, the dashboard stack, firewall |
| 2 | [02-domain-and-https.md](02-domain-and-https.md) | Web address at GoDaddy, HTTPS certificate and its renewal |
| 3 | [03-wordpress-plugin.md](03-wordpress-plugin.md) | The form on the live website, PHP upload limits, real cron |
| 4 | [04-secrets.md](04-secrets.md) | Every password and secret: where it lives, how to make it, who holds it |
| 5 | [05-hr-accounts.md](05-hr-accounts.md) | Real HR accounts and their roles |
| 6 | [06-email.md](06-email.md) | Sending email through mail.seqfast.com |
| 7 | [07-backups.md](07-backups.md) | Daily encrypted backups off the server, and a restore test |
| 8 | [08-monitoring.md](08-monitoring.md) | What to check, and the alert email for failed deliveries |
| 9 | [09-rollback.md](09-rollback.md) | Going back to the old forms if something goes wrong |
| 10 | [10-as-built.md](10-as-built.md) | **What is running today**, updates, putting things back, open items |

Guide 6 (email) must be done before anyone signs in to the dashboard, because
every sign-in needs a code sent by email. The usual order is 1, 2, 4, 6, 5,
3, 7, 8, and read 9 before the switch-over.

## Placeholders to fill in

Replace each placeholder with the real value when you run a command. Never
write real passwords, secrets, real names or real email addresses of HR staff
into these files or anywhere in git.

| Placeholder | What it is | Example (not real) |
|---|---|---|
| `<SERVER_IP>` | Public IP address of the new dashboard server | `203.0.113.10` |
| `<SSH_USER>` | Your login name on the dashboard server (has sudo) | `ubuntu` |
| `<DASHBOARD_HOST>` | Web address of the dashboard, to be confirmed | `hiring.seqfast.com` |
| `<ADMIN_EMAIL>` | Mailbox that gets the Administrator's sign-in codes | a staff mailbox |
| `<HR_CONTACT_EMAIL>` | Address applicants are told to write to | a shared HR inbox |
| `<ALERT_EMAIL>` | Who is emailed when the form cannot deliver an application | a staff mailbox |
| `<CERT_EMAIL>` | Who gets certificate expiry warnings from Let's Encrypt | a staff mailbox |
| `<INGEST_USER_EMAIL>` | Name of the website's delivery account on the dashboard (no mail is sent to it) | `wp-ingest@hiring.seqfast.com` |
| `<TEST_EMAIL>` | A mailbox you can read, for test emails | your own work mailbox |
| `<WP_PATH>` | Folder of WordPress on the website server | `/var/www/html` |
| `<WEB_USER>` | User the website's web server runs as | `www-data` |
| `<PHP_VERSION>` | PHP version on the website server | `8.3` |
| `<BACKUP_REMOTE>` | Name of the backup destination in rclone (guide 7) | `offsite:sqf-backups` |
| `<PASSWORD_MANAGER>` | Where staff keep the passwords and secrets (guide 4) | to be decided |

## Words used

- **Dashboard server**: the new server for the HR dashboard. Not the
  website server.
- **Website server**: the server that runs seqfast.com (WordPress). The
  dashboard never goes there.
- **Stack**: the set of Docker containers that make up the dashboard
  (database, app, workers, virus scanner, web server).
- **Desk**: Frappe's own back office. Only the Administrator uses it. HR
  staff use the HR screen at `/hiring`.
- The folder is called `local-frappe` because it was first built on a laptop.
  The server uses the same folder and files.
