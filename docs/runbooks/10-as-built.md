# 10. What is running today (as built, 2026-12-16)

Read this first. Guides 1 to 9 were written before the final set-up was
decided; this guide says what was actually built, where each piece lives,
how to update it, how to put it back, and what is still open.

Dashboard app **0.3.20**, form plugin **0.6.5**.

Server addresses, SSH ports and passwords are **not** written here (this
repository is public). They are kept with staff (guide 4). Below,
`<DASHBOARD_SSH>` means the SSH command for the dashboard server and
`<WEBSITE_SSH>` the one for the website server.

## The three pieces

| What | Address | Runs on |
|---|---|---|
| Careers page (with the form inside it) | https://seqfast.com/new_data/careers.html | Website server, plain HTML in `/var/www/seqfast/new_data` |
| Application form | https://hiring.seqfast.com/apply/ | Dashboard server, Docker project `sqf-local-wp` |
| HR dashboard | https://hiring.seqfast.com/login | Dashboard server, Docker project `sqf-local-frappe` |

How an application travels:

1. The applicant opens the careers page. The form is shown inside it in a
   frame (`<iframe id="sqf-apply-frame">`), loaded from `hiring.seqfast.com/apply/`.
2. They submit. The form checks everything, saves the application in its
   outbox and shows a reference number (`SQF-...`).
3. The form sends it to the dashboard (signed with the shared secret). A
   timer makes sure this happens within 5 minutes even on a quiet day.
4. HR sees it on the dashboard and gets the new-application email.

Note: `hiring.seqfast.com/new_data/...` does **not** exist (it gives a 404
page). The careers page is only on `seqfast.com`.

## Where things live on the dashboard server

| Item | Place |
|---|---|
| Code (a copy of this repository) | `/opt/recruitment` |
| Dashboard | `/opt/recruitment/local-frappe` (settings and secrets in `.env`, mode 600) |
| Form | `/opt/recruitment/local-wp` (settings and secrets in `.env`, mode 600; uses `COMPOSE_FILE=compose.yaml:compose.server.yaml`) |
| Form plugin | `/opt/recruitment/wp-plugin/sqf-application-form`, read straight from the code copy |
| Web server | The server's own Apache. `/etc/apache2/sites-available/hiring.seqfast.com-le-ssl.conf` sends `/apply/` to the form (`127.0.0.1:8091`) and everything else to the dashboard (`127.0.0.1:8090`). Backup of the file before the form was added: `.bak-before-apply` |
| Account script | `~/hr-account.sh` in the server user's home (guide 5; option 5 = Director) |

Both Docker projects listen on the server's own loopback only; Apache is the
only way in from outside. The form's admin pages (`/apply/wp-admin`,
`wp-login.php`, `xmlrpc.php`, `wp-json`) are blocked on purpose.

### Quick health check

```bash
for u in https://seqfast.com/new_data/careers.html https://hiring.seqfast.com/apply/ https://hiring.seqfast.com/login; do curl -s -o /dev/null -w "%{http_code}  $u\n" "$u"; done
```

**Check it worked:** three lines starting with `200`.

On the dashboard server:

```bash
cd /opt/recruitment/local-frappe && docker compose ps --format '{{.Service}} {{.Status}}'
```

```bash
cd /opt/recruitment/local-wp && docker compose ps --format '{{.Service}} {{.Status}}'
```

**Check it worked:** every service says `Up`; `db`, `backend`, `frontend`,
`redis-*` and `wordpress` say `healthy`. The form project has `db`,
`wordpress` and `wp-timer`.

### Are applications stuck?

```bash
cd /opt/recruitment/local-wp && docker compose exec -T wordpress sh -c 'echo "waiting: $(ls /var/sqf-outbox/submissions | wc -l)"; grep -E "event=(delivered|delivery_failed)" /var/log/wordpress/debug.log | tail -5'
```

**Check it worked:** `waiting: 0`, or a small number that drops within
5 minutes. A `delivery_failed` line names the reason (for example `http_415`
= the dashboard refused a file). Note: on this server the form cannot send
the failure alert email of guide 8 (no email sending is set up for the form,
and its admin pages are blocked), so run this check now and then. A failed
application is kept for a while and then deleted automatically; to send it
again, ask a developer.

## Updating

Always update the dashboard before the form when both change.

### The form (plugin)

The form reads the plugin straight from the code copy, so pulling is enough:

```bash
cd /opt/recruitment && git pull --ff-only origin main
```

**Check it worked:** the form page loads the new version:

```bash
curl -s https://hiring.seqfast.com/apply/ | grep -o 'sqf-form.js?ver=[0-9.]*'
```

### The dashboard

```bash
cd /opt/recruitment && git pull --ff-only origin main && cd local-frappe && ./build.sh && docker compose up -d --wait
```

```bash
docker compose exec -T backend bench --site "$(grep '^FRAPPE_SITE_NAME=' .env | cut -d= -f2-)" migrate
```

The build takes a few minutes and the old version keeps running while it
builds. The dashboard is down for about a minute during `up -d`; the form
keeps taking applications and delivers them once the dashboard is back.

**Check it worked:** `bench --site ... list-apps` shows the new
`recruitment_dashboard` version, and the login page loads.

### The careers page

The page is a plain file on the website server. To change it, copy it to
your computer, edit it, keep a backup on the server, then put it back:

```bash
<WEBSITE_SSH> 'cd /var/www/seqfast/new_data && cp -p careers.html careers.html.bak-$(date +%F)'
```

Upload the edited file as `careers-test.html` first, check
https://seqfast.com/new_data/careers-test.html, then rename it to
`careers.html` and delete the test copy.

What the page needs for the form, and must keep:

- the `<iframe id="sqf-apply-frame" ... src="https://hiring.seqfast.com/apply/">`
  inside the "Tell us about you" section;
- the small script before `hena.js` that sizes the frame, scrolls to it,
  and sends the team when "Apply for this team" is clicked;
- the `data-sqf-team="..."` value on each team button.

## Posts and team cards

The form has **64 posts**. Each belongs to one team on the careers page, so
"Apply for this team" lists only that team's posts (with a "Show all posts"
button).

| Team (card) | Key | Posts |
|---|---|---|
| Software engineering | `software` | 3 |
| Mobile development | `mobile` | 3 |
| Data and analytics | (none) | 0, the button shows all posts |
| Video and animation | `video` | 1 |
| PE teachers and coaches | `pe` | 49 |
| Programmes and field operations | `programmes` | 2 |
| Customer Relationship Managers | (none) | 0, the button shows all posts |
| Regional Sales Managers | `sales` | 2 |
| Hostel and support staff | `support` | 4 |

To open, close or move a post, a developer changes two places, then
updates the form as above:

1. `wp-plugin/sqf-application-form/includes/class-sqf-config.php`: `jobs()`
   (the post) and `teams()` (its team). The unit tests check that every post
   is in exactly one team.
2. The careers page: the "Open posts (n): ..." line on that team's card
   (this text is typed into the page, so it does not update by itself).

The dashboard has its own list of positions (`local-frappe/seed/positions.json`,
loaded in guide 1, step 11); a new post must be added there too.

## HR accounts

See guide 5. On the dashboard server:

```bash
./hr-account.sh
```

Choose **1** for HR (Hiring Admin), **5** for the Director (same powers and
emails as Hiring Admin, shown as "Director"), **2** for the admin manager
(Hiring Manager). Each person gets a "set your password" email.

Test accounts: the manager and interviewer test logins are **disabled**. The
admin test login is still **on**, so someone can sign in until the real
accounts work. Disable it (guide 5, step 4) once the real HR Admin has
signed in.

## Putting things back

| What went wrong | How to go back |
|---|---|
| Careers page looks wrong | On the website server, in `/var/www/seqfast/new_data`: `cp -p careers.html.bak-2026-12-16-v3 careers.html` (before the team post lists), `...-v2` (before the full-width form), `careers.html.bak-2026-12-16` (the original page with its own form, before ours) |
| A form update broke the form | `cd /opt/recruitment && git log --oneline -5`, then `git checkout <previous commit> -- wp-plugin` and reload the form page. Tell a developer |
| A dashboard update broke the dashboard | Guide 9, part C2 |
| Stop the form showing on the careers page | Put back `careers.html.bak-2026-12-16` (the original page) as above |
| Apache change broke the site | `sudo cp -p /etc/apache2/sites-available/hiring.seqfast.com-le-ssl.conf.bak-before-apply /etc/apache2/sites-available/hiring.seqfast.com-le-ssl.conf && sudo apache2ctl configtest && sudo systemctl reload apache2` (this also removes the form's address) |

## If something is wrong

| What you see | Likely cause and fix |
|---|---|
| The careers page shows an empty box where the form should be | The form refuses to be shown inside other sites except `seqfast.com` and `www.seqfast.com` (`SQF_EMBED_ORIGINS` in `local-wp/compose.server.yaml`). If the page moves to another address, add it there, then `cd /opt/recruitment/local-wp && docker compose up -d` |
| The form is cut off or has a scrollbar inside the page | The sizing script on the careers page is missing or changed (see "The careers page" above) |
| Applications are not reaching the dashboard | Run "Are applications stuck?" above. Check `wp-timer` is `Up`, the dashboard is up, and both `.env` files have the same shared secret (guide 4) |
| An applicant says a PDF was refused as "damaged" | The file is broken or has no pages. Ask them to open it and save or print it again as a PDF. The form refuses exactly what the dashboard would refuse |
| A 404 "There's nothing here" page | Wrong address: the careers page is on `seqfast.com`, not `hiring.seqfast.com` |

## Still open at handover

- **No automatic backups** of the dashboard. They were left out on
  2026-12-04; guide 7 sets them up. Until then a server failure would lose
  applications and HR notes.
- **Privacy note** at the bottom of the form still says
  "(DRAFT: to be approved by HR.)". HR approves the wording, then a developer
  removes "DRAFT" (`includes/class-sqf-form.php`).
- **Failure alert email** from the form is not set up on this server (see
  "Are applications stuck?"). Setting up email for the form (guide 6 values
  in `local-wp`) would make failed deliveries reach a staff inbox.
- **Real HR accounts** (above), then disable the admin test login.
- **Secrets to staff** (guide 4), and remove the developer's SSH access from
  both servers.
- **Go/no-go checklist** (`docs/go_no_go.md`): final sign-off.
- The dashboard may move to another web address later. That needs guide 2
  (address and certificate), the Apache file above, `WP_HOME` and the
  ingest URL in `local-wp/.env`, and the frame address on the careers page.
