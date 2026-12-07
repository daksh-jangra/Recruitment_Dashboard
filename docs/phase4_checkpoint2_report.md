# Phase 4, checkpoint 2: hardening review

Date: 2026-12-07. Branch: `phase4-cp2-hardening`. Checked on the local copies only
(Frappe at 127.0.0.1:8090, WordPress at 127.0.0.1:8080). No server and no live site
was contacted. Only fake data was used. You chose to fix findings 2, 4 and 5
(see "Fixes made" below); the others are for the deploy runbook, the server
administrator or staging.

Versions checked: Frappe 15.128.0, ERPNext 15.127.0, HRMS 15.64.10, dashboard app
0.3.15, form plugin 0.5.4, WordPress 6.8.5, PHP 8.0.15 (the same as the live site).

## Summary

| # | Finding | How serious | Suggested fix |
|---|---------|-------------|---------------|
| 1 | The live web server runs software that no longer gets security fixes | High | New server or upgrade before go-live; we test the form on new versions locally |
| 2 | The end-to-end test leaves back-office accounts behind | Medium | **Fixed** |
| 3 | Security headers come from the Docker setup only; the HR screen has no CSP | Medium | Put the headers in the deploy runbook and check them on staging |
| 4 | The application form can be shown inside another website | Low to medium | **Fixed** |
| 5 | Frappe has 2 newer bug-fix releases | Medium | **Fixed** |
| 6 | HR search words are kept in web addresses and the web server log | Low | Keep web server logs short (for example 30 days) |
| 7 | Server settings file and private files are readable by every server user | Low (Docker), Medium (other setups) | Tighten permissions in the deploy runbook |
| 8 | Frappe writes typed text to its log if an HR action crashes | Low | No code change; keep logs short |
| 9 | WordPress lists its user names and leaves `xmlrpc.php` open | Low | Close both on the rebuilt live site |
| 10 | Sign-in cookie "HTTPS only" flag cannot be checked without HTTPS | Check | Check on staging |

## Findings

### 1. The live web server software is out of support (High)

The live host runs Ubuntu 18.04 (standard support ended May 2023), PHP 8.0.15 (PHP 8.0
stopped getting fixes in November 2023; its last release was 8.0.30) and WordPress 6.8.5
(latest is 7.1.5). Supported PHP versions today are 8.2 to 8.6. This server was also
found compromised on 2026-12-01.

Suggested: the rebuilt or new WordPress server uses a supported Ubuntu, PHP 8.3 or 8.4
and the latest WordPress. Before that, we run the plugin's tests on those versions locally
(the plugin says "Requires PHP 8.0" and "Requires WordPress 6.8", so it should work, but
it has never been tested on them). The server change itself is for the server administrator.

### 2. Test accounts left in the back office (Medium)

`local-frappe/tests/test_ingest_e2e.py` creates two back-office accounts on every run
(`fake.staff.*` and `fake.hr.*`, "System User" with random passwords) and never removes
them. There are now 80 of them locally. They can open the Frappe back office, which
only Administrator should reach.

Locally this is harmless (nobody knows the passwords). But checkpoint 6 plans an
end-to-end check on staging, and running this test there would leave back-office
accounts behind.

Suggested:
- the test disables and deletes its two accounts when it finishes;
- delete the 80 leftover accounts locally;
- add a check to the access test that fails if any enabled back-office account other
  than Administrator exists.

### 3. Security headers depend on the server setup (Medium)

The headers seen on every Frappe page (HSTS, X-Frame-Options, nosniff, Referrer-Policy)
are added by the web server inside the official Docker image, not by our app. The
production plan (`ops/install_frappe.md`) is not decided yet; a different setup may not
add them. The HR screen pages also have no Content-Security-Policy (only documents and
records have one), and the web server shows its version number (`nginx/1.22.1`).

Suggested: the deploy runbook (checkpoint 5) lists the required headers, and the staging
check confirms them. Adding a CSP to the HR screen pages is possible from our app but
needs a full screen re-test; I suggest it as optional.

### 4. The application form can be framed (Low to medium)

The WordPress form page sends no "do not frame" header, so another website could show
our form inside its own page and trick people into filling it in there
("clickjacking").

Suggested: the plugin sends `X-Frame-Options: SAMEORIGIN`,
`Content-Security-Policy: frame-ancestors 'self'` and `X-Content-Type-Options: nosniff`
on pages that show the form. Small change, with a test.

### 5. Frappe updates are available (Medium)

All published Frappe, ERPNext and HRMS security fixes for version 15 up to
15.127.1 are already in our versions. Newer releases exist: Frappe 15.130.0
(includes permission and "sanitize content" fixes), ERPNext 15.128.0, HRMS 15.64.11.

Suggested: update to the latest version 15 releases before staging, re-run every test
suite, and include "update Frappe every month" in the handover guide.

### 6. HR search words in web addresses (Low)

The search box sends its text in the web address (`?q=...`), and the HR screen also
shows it in the browser's address bar. So a searched name or phone number is kept in the
web server's request log and in the browser history.

Suggested: keep web server logs for a short time (for example 30 days) on the server.
Changing how search is sent is possible but would also change saved filters; not
suggested now.

### 7. File permissions on the server (Low in Docker, Medium otherwise)

Inside the Frappe container, `site_config.json` (database password and encryption key)
is readable by every user (`644`), and private files are `644` in a `755` folder. In
Docker only one user exists, so this is fine there. On a normal server install, other
server users could read them.

Already good: the form's outbox is `700`/`600` and outside the website folder;
quarantined uploads are `700`; `wp-config.php` is not writable by the web server.

Suggested: the deploy runbook sets `site_config.json` to `600` and private files to
`640`/`750` if production is not Docker.

### 8. Frappe's error log and typed text (Low)

When any request crashes, Frappe writes the request's form data to `logs/frappe.log`.
For applications, our app already removes this data first: the last such log line with
application data is from 2026-12-02, before that guard was added, and none since across
many test runs. Other HR actions (notes, email text) are not guarded, so a crash there
could log the typed text. HR accounts never see technical error details (they are
"Website User" accounts; Frappe shows details only to back-office accounts).

Suggested: no code change; keep logs short (same as point 6). Optionally clear the old
local log lines (fake data only).

### 9. WordPress-wide settings (Low)

Locally, WordPress lists its user names at `?rest_route=/wp/v2/users` and `?author=1`,
and `xmlrpc.php` answers. These are WordPress defaults, not our plugin, but they help
attackers guess admin user names and passwords.

Suggested: close both on the rebuilt live site (a server rule or a well-known security
plugin, your choice).

### 10. Sign-in cookie over HTTPS (Check)

Frappe marks the sign-in cookie "HTTPS only" when it sees the request came over HTTPS.
This cannot be checked locally. Suggested: check it on staging (the cookie `sid` must
show `Secure`).

## Fixes made (2026-12-07)

You chose findings 2, 4 and 5.

- **Finding 2.** `local-frappe/tests/test_ingest_e2e.py` now deletes its two
  back-office accounts when it finishes, even if a check fails on the way (new check:
  "the test's two back-office accounts are deleted afterwards"). The access test has a
  new check: "no enabled back-office (System User) account other than Administrator".
  The 80 leftover accounts were deleted locally.
- **Finding 4.** The form plugin (now 0.5.5) sends `X-Frame-Options: SAMEORIGIN`,
  `Content-Security-Policy: frame-ancestors 'self'` and `X-Content-Type-Options: nosniff`
  on pages that show the form, also after a submission with errors. 4 new checks.
- **Finding 5.** Updated to Frappe 15.130.0, ERPNext 15.128.0 and HRMS 15.64.11
  (`local-frappe/compose.yaml` with the new official image digests, `apps.json`,
  `verify.sh`, `README.md`, `docs/design.md`). Rebuilt and migrated. The PDF protection
  and the point where our access guard runs are unchanged in 15.130.0.

Test results after the fixes, all on Frappe 15.130.0:

| Suite | Result |
|---|---|
| Dashboard unit tests | 132 pass |
| Frappe stack checks (`verify.sh`) | 52 pass |
| WordPress stack checks | 20 pass |
| Form plugin | 534 pass |
| Connectivity tool | 6 pass |
| Ingest end to end | 80 pass |
| Form to dashboard | 54 pass |
| Access | 182 pass |
| Applications | 179 pass |
| Documents | 155 pass |
| Interviews | 216 pass |
| Emails | 76 pass |
| Retention | 68 pass |
| Sign-in and audit (lock-out on) | 99 pass |

1,853 checks, 0 failed. The lock-out was set back to 0 for local testing afterwards.

Note: the first rebuild failed because the laptop's disk was full (300 MB free).
Docker's old build cache (19.8 GB) was cleared and Docker Desktop restarted; the local
databases came back healthy.

## What passed

- **Rate limits.** The only public method is the form ingest: 120 requests a minute
  from the website server, and 10 a minute per applicant IP. The form itself allows 5
  applications and a capped number of attempts per IP per hour, and the visitor's IP
  cannot be faked through a header.
- **Sign-in.** 4 wrong passwords or wrong 6-digit codes lock the account for 10
  minutes, with a "too many requests" reply (429). Password reset is limited to 3 an
  hour; sessions end after 8 hours; a password policy is on; every account needs the
  emailed code.
- **Lock-out after an update.** Set to 0, ran `migrate`, it came back as 4. Set back to
  0 for local testing.
- **Back office.** Administrator is the only real back-office account. HR accounts are
  refused at Desk and all of Frappe's general data addresses (181 access checks pass).
- **Error pages.** Visitors and HR accounts get short messages only; a failed form
  delivery says "internal_error" and nothing more.
- **Logs.** The WordPress plugin log lists only safe fields (reference, job, codes); the
  2 number matches found were inside reference codes. The ingest guard against logging
  application data works.
- **Documents.** Served with no-cache, nosniff and a strict CSP. The record PDF template
  escapes all applicant text, and Frappe turns off JavaScript and local file access when
  making PDFs.
- **Libraries.** 159 Python libraries checked against osv.dev: `pdfkit` has a known
  issue that Frappe (15.128 and 15.130) already blocks; `filelock` issues need someone already signed
  in to the server (mostly Windows). No action.

## Assumptions to verify

1. The live WordPress will be rebuilt or moved, so its PHP and WordPress versions can be
   upgraded (finding 1).
2. The end-to-end test will be run on staging in checkpoint 6 (finding 2).
3. Production Frappe may not use Docker; this is decided in checkpoint 4 (findings 3, 7).
4. Web server logs on the new server can be kept for a short time (findings 6, 8).
5. No one other than Administrator needs the Frappe back office after go-live.
