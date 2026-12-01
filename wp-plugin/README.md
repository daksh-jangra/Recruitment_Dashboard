# Sequoia Application Form (WordPress plugin)

Checkpoint 3 of the application-form project. Implements
[`docs/application_form.md`](../docs/application_form.md): one form for every
Careers post, server-side validation, upload checks, and a private outbox.
**Sending applications to the HR dashboard is not part of this phase.**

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
  submissions/<uuid>/meta.json         reference, job title, time, status
  submissions/<uuid>/files/<random>.pdf|jpg|png
  refs/<reference>                     reservation (guarantees uniqueness)
  tmp/                                 staging; empty when idle
```

## Security measures

- File type decided from file content (`finfo`), and it must agree with the
  extension and the slot's allowed types; images must decode; PDFs must start
  with `%PDF-` and not be encrypted. 5,000,000 bytes per file, 10 files and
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
| `tests/unit.php` (199 checks) | Every validation rule and message, upload type/size/content checks, signature checks, totals, tokens, reference format and uniqueness, IP handling, log redaction, outbox permissions, duplicates and failure clean-up |
| `tests/http.php` (107 checks) | Real multipart submissions to the local site: valid flow and confirmation, duplicates and shared tokens, tampered tokens, XSS reflection, disguised and oversized files, encrypted PDF, blank signature, request over `post_max_size`, honeypot, hidden teaching sections, rate limit, outbox permissions, PII absent from the debug log |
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
- Rate limiting uses WordPress transients (database); with a persistent
  object cache they move to the cache. Counting is approximate under
  simultaneous requests.
