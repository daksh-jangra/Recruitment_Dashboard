# Sequoia Application Form (WordPress plugin)

Checkpoint 3 of the application-form project. Implements
[`docs/application_form.md`](../docs/application_form.md): one form for every
Careers post, server-side validation, upload checks, a private outbox, and
(since 0.4.0, phase 2) signed delivery of each application to the HR dashboard
(see [`docs/ingest_api.md`](../docs/ingest_api.md)).

| Folder | Deployed? | Purpose |
|---|---|---|
| `sqf-application-form/` | Yes (later) | The plugin |
| `tests/` | **Never** | Unit and HTTP security tests; mounted outside the web root locally |

## Using it

Add the shortcode `[sqf_application_form]` to a page. Link to it from job
posts with `?job=<id>` to pre-select the position, for example
`/?page_id=55452&job=tgt-math`. The job list is in
`includes/class-sqf-config.php` and currently holds **fake sample positions**;
it can also be changed with the `sqf_jobs` filter.

`wp-config.php` must define `SQF_OUTBOX_DIR` as an absolute directory
**outside the web root** that the web server can write to. Without it the
form refuses every application with "We could not save your application" and
administrators see a notice in wp-admin. Optionally define
`SQF_TRUSTED_PROXIES` (array of IPs) if a reverse proxy sits in front of
Apache; by default `X-Forwarded-For` is ignored.

## How a submission is handled

1. The form page is sent with no-cache headers and a signed token
   (`uuid.issued_at.HMAC`, valid 24 h) so the server only accepts
   submission IDs it issued.
2. The form posts back to its own page. On `template_redirect`, before any
   output, the plugin checks: request too large for PHP → honeypot → token →
   per-IP rate limit (5 accepted per hour) → all fields → all files.
3. Any error: the same page is shown with an error summary and messages;
   typed values are kept; **nothing about the failed attempt is stored**.
4. Success: files are moved into a staging folder under random names, the
   record is written as JSON, and the folder is renamed into
   `submissions/<uuid>/` in one step. The browser is redirected (303) to a
   confirmation page showing the reference number (it can be reopened for 30 minutes).
5. Re-submitting the same token (double click, back button) shows the original
   reference without creating a second entry. If two different applicants
   ever share a token (for example a cached page), the second gets a new ID.

Outbox layout (directories 0700, files 0600, owned by the web server user):

```text
$SQF_OUTBOX_DIR/
  submissions/<uuid>/submission.json   full record (personal data)
  submissions/<uuid>/meta.json         reference, job title, time, delivery status
  submissions/<uuid>/files/<random>.pdf|jpg|png
  refs/<reference>                     reservation (guarantees uniqueness)
  locks/<uuid>.lock                    one sender at a time per application
  delivered/<uuid>.json                receipt after confirmed delivery (IDs and
                                       times only), deleted after 2 days
  tmp/                                 staging; empty when idle
```

## Delivery to the HR dashboard

Each stored application is sent to the dashboard as a signed request (the
format is in `docs/ingest_api.md`). Settings come from `wp-config.php`,
which reads them from the server environment. The secret is **never** stored
in the database:

| Constant | Purpose |
|---|---|
| `SQF_DASHBOARD_INGEST_URL` | Dashboard endpoint; must be `https://` |
| `SQF_INGEST_HMAC_SECRET` | Shared secret, at least 32 bytes |
| `SQF_INGEST_ALLOW_HTTP` | Local Docker only: allow `http://` |

Without them nothing is sent; applications wait safely in the outbox and
administrators see a notice once any are waiting.

- **When:** right after an application is stored (a one-off WP-Cron event)
  and every 5 minutes for anything still waiting (at most 20 per run).
- **Real cron is preferred.** WP-Cron only runs when someone visits the site.
  On a server, set `DISABLE_WP_CRON` to `true` and run
  `wp cron event run --due-now` from the system cron every 5 minutes.
- **Retries:** network errors, 401, 429 and 5xx are retried after 1, 2, 4 … up
  to 360 minutes (±20%), counted from when the attempt ended (a hanging
  dashboard can hold a request for up to 60 seconds), for up to 15 attempts (about 45 hours). After that,
  or right away on 400/409/413/415/422, the application is marked **failed**.
- **Deleting the local copy:** only after the dashboard replies with the same
  submission UUID **and** the same `SQF-…` reference. A small receipt (IDs and
  times, no personal data) is kept for 2 days, so if the applicant submits the
  same form again (back button, double click; the form is valid for 24 hours)
  they see their original reference and nothing is sent twice. A file that no longer
  matches its recorded SHA-256 is never sent; the application is marked failed.
- **Resend:** **Tools → Application delivery** (administrators only) lists
  waiting and failed applications by reference, job and error code (no
  personal data), with **Resend** and **Deliver due applications now**. Both
  check the capability and a nonce.
- **One sender at a time:** each application is locked (`flock`) while it is
  sent, so cron and a manual resend can never send it twice in parallel. The
  dashboard also treats a repeat as a duplicate, not a new application.
- **Logs:** `delivered`, `delivery_retry` and `delivery_failed` with UUID,
  reference, HTTP status/error code and attempt number only.

## Security measures

- File type decided from file content (`finfo`), and it must agree with the
  extension and the slot's allowed types; images must decode; PDFs must start
  with `%PDF-`, end with the `startxref` marker every complete PDF has (so a
  cut-off file is refused at once rather than later by the dashboard), and not
  be encrypted. 5,000,000 bytes per file, 10 files and
  20,000,000 bytes per application.
- Every value is validated against an allowlist or pattern; arrays sent in
  place of strings are rejected; control characters and `<` `>` are rejected
  in text; unknown fields (for example `aadhaar`) are ignored and not stored.
- Server-owned values cannot be overridden by the browser: declaration text,
  fixed qualification names, experience totals, job title.
- B.Ed./CTET answers and certificates are discarded for posts where they are
  hidden, even if a crafted request sends them.
- All output is escaped; error messages never repeat what the applicant typed.
- Logs contain only event codes, UUIDs, references, job IDs and field names —
  never names, emails, phone numbers, addresses or filenames.

## Tests

With the local site running (`local-wp/setup.sh`), from the project root:

```sh
wp-plugin/tests/run.sh
```

**This resets local test state** — it empties the local outbox, deletes all
transients and clears the local debug log — and refuses to run unless the
WordPress environment type is `local`. It runs:

| Suite | What it covers |
|---|---|
| `tests/unit.php` (276 checks) | Sender: signing and exact bytes sent, retry timing, which replies count as success, downtime then recovery, permanent errors, gave-up, damaged local files, locks. Also every validation rule and message, upload type/size/content checks, signature checks, totals, tokens, reference format and uniqueness, IP handling, log redaction, outbox permissions, duplicates and failure clean-up |
| `tests/http.php` (110 checks) | Real multipart submissions to the local site: valid flow and confirmation, duplicates and shared tokens, tampered tokens, XSS reflection, disguised and oversized files, encrypted PDF, blank signature, request over `post_max_size`, honeypot, hidden teaching sections, rate limit, outbox permissions, PII absent from the debug log, logged-out delivery actions refused |
| `tests/delivery.php` (39 checks; 38 when the site is connected to a dashboard) | Inside WordPress, against a fake dashboard: cron schedule, the HTTP settings used (POST, no redirects, TLS verified), per-application cron event, admin page access (logged out, subscriber, bad nonce, path-like IDs), resend, no personal data or secret on the page or in the log |
| Container log check | No fake applicant data in the Apache/PHP container log |

Also run `local-wp/verify.sh` for the environment checks.

## Known limits / TODO(verify)

- Encrypted-PDF detection is a heuristic (`/Encrypt` in the trailer). Check
  with files from the tools applicants actually use.
- Signature blank check needs PHP GD on the live host.
- The positions list (64 posts) was copied from the live Careers page on
  2026-12-01 and still needs HR confirmation; the declaration and privacy
  texts are drafts.
- Not yet styled against the real Divi theme (no Divi files locally yet).
- Delivery: the 6-hour cap, 15 attempts and 5-minute schedule are choices to
  confirm with HR. A send can use up to about twice the application's size in
  memory (about 40 MB at the 20 MB limit).
- WP-Cron does not run reliably in the local container (no loopback request);
  locally use `wp cron event run --due-now`. Real cron is assumed on the server.
- Rate limiting uses WordPress transients (database); with a persistent
  object cache they move to the cache. Counting is approximate under
  simultaneous requests.
