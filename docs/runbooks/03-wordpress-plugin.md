# 3. WordPress plugin on the live website

> **As built (2026-12-16):** the form was **not** put on the website's
> WordPress. It runs on the dashboard server at `https://hiring.seqfast.com/apply/`
> and is shown inside the careers page on seqfast.com. See
> [10-as-built.md](10-as-built.md). This guide is kept for a later move of
> the form onto the website.

Installs our application form plugin (`wp-plugin/sqf-application-form`,
version 0.6.0) on the live website, so it can send applications to the
dashboard.

The website stays on its own server. Most steps on that server are done by
its **server administrator**; this guide says exactly what to ask for.

**Stop first if any of these is not true**

- The live WordPress site has been **confirmed clean or rebuilt**. On
  2026-12-01 suspicious files were found on it. The form must not go on that
  site until this is settled (gate in `docs/go_no_go.md`).
- The dashboard is set up and reachable over HTTPS (guides 1 and 2), with
  email working (guide 6). The dashboard is always installed or updated
  before the plugin.
- You have the HMAC secret ready to copy (guide 4). You never type it into
  chat, email or a document.

Commands marked **(website server)** run on the website server, usually by
its administrator. **(laptop)** runs on your computer.

---

## Step 1. Raise the PHP upload limits

What the plugin really needs, from its code
(`includes/class-sqf-config.php`): each file up to 5,000,000 bytes, up to 25
files, and **40,000,000 bytes of files in total**, plus a drawn signature (up
to 1 MB) and the form text. PHP throws away the whole application if it is
bigger than `post_max_size`, so that limit must be above 40 MB.

Note: `docs/go_no_go.md` still says `post_max_size` 25M and
`max_file_uploads` 11. That was right for the older form (20 MB, fewer
files). The current form needs the values below.

Ask the server administrator to set these for the **web** PHP (the one
Apache uses, not the command line):

| Setting | Value | Why |
|---|---|---|
| `post_max_size` | `45M` or more | 40 MB of files plus the signature and form text |
| `upload_max_filesize` | `5M` or more | Each file up to 5,000,000 bytes (5M is 5,242,880) |
| `max_file_uploads` | `25` or more | CV, photo, signature, up to 11 qualification proofs, up to 10 job proofs (24 at most) |
| `memory_limit` | `256M` | Value the form was tested with locally; sending one application can use about twice its size in memory |
| `max_execution_time` | `180` | Value the form was tested with locally (slow uploads) |

On 2026-12-01 the live server had `post_max_size` 12M and
`upload_max_filesize` 12M, with PHP running as an Apache module. There, the
file is usually `/etc/php/<PHP_VERSION>/apache2/php.ini`, and Apache is
restarted afterwards (`sudo systemctl restart apache2`). If the rebuilt server
uses PHP-FPM, the file is `/etc/php/<PHP_VERSION>/fpm/php.ini` and the
service is `php<PHP_VERSION>-fpm`.

**Check it worked:** in wp-admin, open **Tools > Site Health > Info >
Server**. "PHP post max size" shows 45M or more, "Upload max filesize" 5M
or more, "PHP memory limit" 256M, "PHP time limit" 180.

`max_file_uploads` is not shown there. The administrator checks it like this
(it makes a temporary page, reads it once, and deletes it at once):

**(website server)**

```bash
cd <WP_PATH> && P="sqf-check-$(openssl rand -hex 8).php" && echo '<?php echo ini_get("max_file_uploads");' | sudo -u <WEB_USER> tee "$P" > /dev/null && curl -s "https://seqfast.com/$P"; echo; sudo rm -f "$P"
```

Prints `25` or more.

## Step 2. Make the private outbox folder

Each accepted application is saved here first, then sent. It holds personal
data, so it must be **outside** the website folder and readable only by the
web server user.

**(website server)**

```bash
sudo mkdir -p /var/sqf-outbox && sudo chown <WEB_USER>:<WEB_USER> /var/sqf-outbox && sudo chmod 700 /var/sqf-outbox
```

**Check it worked:**

```bash
sudo ls -ld /var/sqf-outbox
```

Shows `drwx------` and `<WEB_USER> <WEB_USER>`. The path must not be inside
`<WP_PATH>`.

## Step 3. Put the secret in a server-only file

The HMAC secret is the same value as `RECRUITMENT_INGEST_HMAC_SECRET` on the
dashboard (guide 4). It never goes into `wp-config.php`, the WordPress
database, or git.

**(website server)** create the file, readable only by root and the web
server:

```bash
sudo install -m 640 -o root -g <WEB_USER> /dev/null /etc/sqf-application-form.env
```

```bash
sudo nano /etc/sqf-application-form.env
```

Type one line, then paste the secret after the `=` (no spaces, no quotes),
save and close:

```text
SQF_INGEST_HMAC_SECRET=
```

Then make the web PHP see it. With PHP as an Apache module, Apache reads
`/etc/apache2/envvars` when it starts:

```bash
echo 'set -a; . /etc/sqf-application-form.env; set +a' | sudo tee -a /etc/apache2/envvars > /dev/null && sudo systemctl restart apache2
```

**Check it worked:** the file has the right owner, and the secret's length is
64 characters (the secret itself is not shown):

```bash
sudo ls -l /etc/sqf-application-form.env && sudo sh -c '. /etc/sqf-application-form.env; printf "%s" "$SQF_INGEST_HMAC_SECRET" | wc -c'
```

Shows `-rw-r----- root <WEB_USER>` and `64`.

TODO(verify) on staging: that WordPress sees the value through `getenv()`
(step 7's delivery test proves it). With PHP-FPM instead of an Apache module,
the administrator adds `env[SQF_INGEST_HMAC_SECRET] = ...` to the FPM pool
file instead of `envvars`; that file must also be readable by root only.

## Step 4. Add the settings to wp-config.php

**(website server)** open `<WP_PATH>/wp-config.php` and add these lines
**above** the line `/* That's all, stop editing! */`. Replace the
placeholders.

```php
// Sequoia application form (docs/runbooks/03-wordpress-plugin.md).
define( 'SQF_DASHBOARD_INGEST_URL', 'https://<DASHBOARD_HOST>/api/method/recruitment_dashboard.api.ingest' );
define( 'SQF_OUTBOX_DIR', '/var/sqf-outbox' );
define( 'SQF_DELIVERY_ALERT_EMAIL', '<ALERT_EMAIL>' );
// The signing secret comes from the server environment, never from this file.
$sqf_secret = getenv( 'SQF_INGEST_HMAC_SECRET' );
if ( false !== $sqf_secret && '' !== $sqf_secret ) {
	define( 'SQF_INGEST_HMAC_SECRET', $sqf_secret );
}
unset( $sqf_secret );
// Real cron runs WordPress's scheduled jobs (step 6).
define( 'DISABLE_WP_CRON', true );
```

Never add `SQF_INGEST_ALLOW_HTTP`. It is for the laptop only. Without it the
form only sends over `https://`, which is what we want.

Add `SQF_TRUSTED_PROXIES` only if a proxy or CDN (for example Cloudflare)
sits in front of the website. TODO(verify) with the administrator. Without
it, the form uses the visitor's direct address, which is right when there is
no proxy.

**Check it worked:**

```bash
sudo php -l <WP_PATH>/wp-config.php
```

Says `No syntax errors detected`. The website still opens normally.

## Step 5. Install and activate the plugin

**(laptop)** make the plugin zip (the `tests` folder is never included):

```bash
cd wp-plugin && zip -r ../sqf-application-form-0.6.0.zip sqf-application-form -x '*.DS_Store' && cd ..
```

In wp-admin: **Plugins > Add New Plugin > Upload Plugin**, choose
`sqf-application-form-0.6.0.zip`, **Install Now**, then **Activate**.

**Check it worked:** **Plugins** lists "Sequoia Application Form", version
0.6.0, active. **Tools > Application delivery** opens, shows no warning about
a missing outbox or missing settings, and shows "Scheduler: Real cron
(DISABLE_WP_CRON is set)".

## Step 6. Real cron: run WordPress's jobs every 5 minutes

WordPress's built-in scheduler only runs when someone visits the site. The
plugin sends applications from scheduled jobs, so a real scheduler runs them
every 5 minutes. This needs WP-CLI on the website server (TODO(verify) with
the administrator: `wp --info`).

`DISABLE_WP_CRON` affects all of WordPress's scheduled jobs, not only ours.
The cron line below runs all of them, so nothing else is lost.

**(website server)** open the web server user's schedule:

```bash
sudo crontab -u <WEB_USER> -e
```

Add this one line, save and close:

```text
*/5 * * * * set -a; . /etc/sqf-application-form.env; set +a; cd <WP_PATH> && wp cron event run --due-now --quiet
```

**Check it worked:** after 5 minutes, in wp-admin **Tools > Site Health >
Status** shows no "scheduled event has failed/late" problem. And:

```bash
sudo -u <WEB_USER> sh -c 'cd <WP_PATH> && wp cron event list --fields=hook,next_run_relative' | grep sqf
```

Shows the plugin's delivery job `sqf_deliver_outbox` with a next run within
5 minutes.

## Step 7. Check the website server can reach the dashboard

This is the "WordPress egress" and "real cron" gate in `docs/go_no_go.md`.
It uses `ops/wp_connectivity_test.php` from the project and sends no
applicant data.

**(laptop)** copy the script:

```bash
scp ops/wp_connectivity_test.php <website server login>:/tmp/
```

**(website server)**

```bash
DASHBOARD_DOMAIN=<DASHBOARD_HOST> php /tmp/wp_connectivity_test.php
```

**Check it worked:** it prints
`PASS: HTTPS DNS/TLS connection established to <DASHBOARD_HOST>:443.`
The first time it also prints a temporary cron line: add it with
`sudo crontab -u <WEB_USER> -e`, wait two minutes, run the script again, and
it prints `PASS: Real cron executed the temporary probe`. Then remove the
temporary line and delete the script (`rm /tmp/wp_connectivity_test.php`).

## Step 8. Create the form page (not linked yet)

In wp-admin: **Pages > Add New**. Title, for example, "Apply". Add a
shortcode block containing:

```text
[sqf_application_form]
```

Publish it as **Private** for now, so only signed-in administrators see it.
Do not change any "Apply Now" button on the Careers page yet; that is the
switch-over (checkpoint 7), and guide 9 explains how to go back.

TODO(verify) on the live Divi theme: set the page's row to full width in the
Divi builder; check that job titles, the red `*` markers and the "Attach"
upload labels look right.

**Check it worked:** open the page while signed in. The form shows. With
`?job=head-coach-archery` added to the address, "Head Coach - Archery" is
already chosen.

## Step 9. One end-to-end test with fake data

Only fake data. Use an invented name and your `<TEST_EMAIL>`.

1. On the private page, fill in the form with fake details and small fake
   PDF/JPEG files, and submit.
2. Note the reference number shown (starts with `SQF-`).
3. Within 5 minutes, **Tools > Application delivery** no longer lists it as
   waiting.
4. Sign in to `https://<DASHBOARD_HOST>/hiring` as HR Admin (guide 5). The
   application is under **New**, with its documents. `<TEST_EMAIL>` gets the
   "Application received" email.
5. Delete the test application: as HR Admin, open **Settings**, section
   **Delete an application on request**. Type the reference, choose reason
   "Other", press **Find application**, then type the reference again to
   confirm.

**Check it worked:** each of the five points above happened. If the
application stays "waiting", look at the error code on **Tools > Application
delivery** and the table in guide 8.
