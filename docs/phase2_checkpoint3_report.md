# Phase 2, checkpoint 3: one format end to end, and the WordPress sender

Date: 2026-12-02. Branch: `phase2-frappe-stack`. Nothing committed yet.
Local only, fake data only. Nothing was deployed.

## Summary

- **The dashboard now accepts the form's own record format** (`sqf-outbox-v1`),
  as you decided. Every field the form collects has a place in the dashboard,
  including the structured address, CTC, notice period, fresher flag,
  qualification levels and talent-pool consent.
- **All checkpoint 2 problems are fixed** and re-tested on the real local
  Frappe site (table below).
- **The WordPress plugin can now send applications** to the dashboard:
  - each request is signed;
  - it retries on its own when the dashboard is down;
  - an administrator can press **Resend** in wp-admin;
  - the local copy is deleted only after the dashboard confirms it received
    exactly that application.
- **All tests pass.**

| Test suite | Result |
|---|---|
| Dashboard unit tests (no site needed) | 55 passed, 0 failed |
| Dashboard end-to-end on the local Frappe site | 77 passed, 0 failed |
| Dashboard environment checks (`local-frappe/verify.sh`) | 41 passed, 0 failed |
| Plugin unit tests | 259 passed, 0 failed |
| Plugin HTTP tests against local WordPress | 110 passed, 0 failed |
| Plugin delivery tests inside WordPress (new) | 39 passed, 0 failed |
| WordPress container log contains no applicant data | Passed |
| WordPress environment checks (`local-wp/verify.sh`) | 20 passed, 0 failed |

**Not done yet (checkpoint 4):** WordPress has not actually sent anything to
the local dashboard. In this checkpoint the sender talked only to a fake
dashboard inside the tests, and the dashboard received only test requests.
The script that connects the two (`local-wp/connect-dashboard.sh`) is ready
but has not been run.

## What changed

### Dashboard (Frappe app `recruitment_dashboard`)

- **New fields** on Job Applicant, in form order:
  - address split into line 1, line 2, city, state and PIN code;
  - current and expected CTC, notice period;
  - fresher flag and total experience;
  - a slot for each document;
  - talent-pool consent;
  - form version, job category, submitted time and received time.

  The declaration and submission details are read-only, so HR cannot change
  them by accident. A small migration step removes the old single "address"
  field.
- **Each applicant record is named by its `SQF-…` reference.** Emails no
  longer appear in record names, links or replies.
- **The ingest endpoint was rewritten** for the form's format:
  - It checks every key and value strictly, using the same rules as the form.
  - It checks the files before it saves anything:
    - type detected from the content;
    - PDFs opened and searched for JavaScript, including hidden and
      compressed places;
    - encrypted or damaged PDFs refused;
    - images decoded.
  - If anything fails, it undoes everything, including files already written.
- **Applicant data stays out of the logs.** The endpoint clears the request
  data before Frappe's error logging can record it. Unexpected errors log only
  the error type.
- **A drift guard** (`dashboard-app/tests/test_plugin_contract.py`) reads the
  plugin's PHP and fails if the limits, document slots, notice periods,
  categories or email length differ between the two sides.

### WordPress plugin (version 0.4.0)

- **Sender** (`class-sqf-sender.php`):
  - builds the signed request from the stored files, after checking that each
    file still matches its recorded fingerprint;
  - decides what each reply means:
    - **confirmed**: same UUID and reference → delete the local copy;
    - **try again later**: network error, 401, 429, 5xx, or a reply that does
      not match;
    - **failed, needs a person**: 400, 409, 413, 415, 422.
  - Retries wait 1, 2, 4, 8 … minutes, up to 6 hours, for at most 15 attempts
    (about 45 hours). After that the application is marked failed. **It is
    never deleted.**
- **Delivery** (`class-sqf-delivery.php`):
  - **When it sends:** right after an application is saved, and every 5
    minutes for anything still waiting. Real (system) cron is the recommended
    way to run this on a server.
  - **Admin page:** **Tools → Application delivery** lists waiting and failed
    applications. It shows only the reference, job, time, status and error
    code, never personal data. It has **Resend** and **Deliver due
    applications now** buttons, and only administrators can use them, with a
    security token (nonce) on every action.
  - **Warnings:** administrators see a warning when an application has failed.
- **Settings:** come from `wp-config.php`, which reads them from the server
  environment. The secret is **not** in the database or in the code. Without
  the settings nothing is sent and applications wait safely.
- **One sender at a time:** a lock per application stops a cron run and a
  Resend click from sending the same application in parallel.
- **Email limit is now 140 characters**, matching the dashboard.

### Local environment

- WordPress passes the dashboard settings through from its gitignored `.env`.
- `local-wp/connect-dashboard.sh` joins WordPress to the shared private
  Docker network. It publishes no ports. It is for checkpoint 4.

## Checkpoint 2 problems: status

| Checkpoint 2 problem | Now |
|---|---|
| Record named by the applicant's email; reference not the form's `SQF-…` | Fixed: named by the `SQF-…` reference; the reply returns UUID and reference |
| File permission hook could give the ingest user access to files | Fixed: the ingest user can only create files during an ingest, and can never read, change or list them; ordinary HR users are unaffected (tested both) |
| Duplicate race: parallel copies got wrong answers | Fixed: 6 parallel copies → all get 200, exactly one record created |
| Orphan files left on disk after a failure | Fixed: files are checked before saving; any failure removes every file written (tested by forcing a failure after the files were written) |
| Applicant data in Frappe's error log | Fixed: the request data is cleared before errors are logged; tested with a unique fake phone number |
| Error replies contained applicant data | Fixed: replies contain short codes only |
| Damaged PDF → 500 | Fixed: 415 |
| PDF JavaScript in the "open action" accepted | Fixed: refused (415), also when hidden in compressed objects |
| Emails up to 254 characters accepted by the form, refused by HRMS | Fixed: 140 on both sides |
| `submitted_at` was the receive time | Fixed: the form's time is kept, and the receive time is stored separately |
| Missing fields, address as one string, different spellings and shapes | Fixed: the dashboard accepts the form's record as it is |
| Files had no slot names | Fixed: one part per slot; CV in HRMS's own CV field |

## How to run the security tests

From the project folder, with Docker running:

```sh
python3 -m unittest discover -s dashboard-app/tests -v
```

```sh
python3 local-frappe/tests/test_ingest_e2e.py
```

```sh
local-frappe/verify.sh
```

```sh
sh wp-plugin/tests/run.sh
```

```sh
local-wp/verify.sh
```

- The first command needs no website.
- The second and third need the local dashboard to be running.
- The last two need local WordPress. `wp-plugin/tests/run.sh` **empties the
  local outbox and debug log first** and refuses to run on anything that is
  not a local site.
- `docs/ingest_api.md` also has curl examples for trying single requests by
  hand: valid, repeated, bad signature, too large, wrong file type. Each was
  run once against the local dashboard and gave the documented result. That
  added one fake applicant to the local dashboard.

## Assumptions and decisions to check

1. **Closed Job Openings (decision needed).** In checkpoint 2 I proposed
   accepting applications for a post that HR closes while the application is
   on its way.
   - HRMS itself refuses to add an applicant to a closed Job Opening, so the
     dashboard answers 422 and WordPress marks the application **failed**.
     Nothing is lost: it stays in the outbox, and an administrator sees a
     warning.
   - To get it in, HR reopens the post briefly and presses Resend. This was
     tested.
   - If you want such applications accepted automatically, that means working
     around HRMS's own rule, so I'd rather you decide.
2. **Retry timing:** at most 6 hours between tries and 15 tries (about 45
   hours), then "failed". Is that the right length for a dashboard outage?
3. **Real cron on the server.** WordPress's built-in cron runs only when
   someone visits the site. Applications could wait longer on a quiet day.
   This is not a deployment step yet; just confirm it is acceptable later.
4. **Memory:** sending one application can use about twice its size in memory
   (about 40 MB for the largest allowed application). Fine locally; to be
   checked against the live PHP memory limit.
5. **Old database columns stay.** Frappe does not delete columns when fields
   are removed (the old single address field, and the old experience dates).
   They are empty and harmless.
6. **Admin settings that conflict with the endpoint:**
   - If an administrator later restricts the allowed file extensions in
     Frappe's System Settings, uploads fail with a 500, and the sender keeps
     retrying until someone fixes the setting.
   - Frappe's per-document attachment limit does not apply to the ingest. Our
     own limit of 10 files does.
7. **Clock difference:** requests are refused if WordPress's clock is more
   than 60 seconds ahead of the dashboard's.
8. **Local only:** the WordPress container talks to the dashboard over plain
   `http://` on a private Docker network. That is allowed only with a
   local-only switch; a real server must use `https://`.
9. **Rate limit:** at most 10 requests per minute per applicant IP address at
   the dashboard. Retries of the same application count too.
10. **Job category** is stored on the applicant as well as on the Job Opening,
    so HR can filter applicants by it. In checkpoint 2 I suggested not storing
    it twice. Tell me if you'd rather drop it.
11. **Still open from your earlier decisions:** whether applicant emails in
    Frappe's database are acceptable ("decide later").

## Next

Checkpoint 4 (only after you approve this one):

- connect local WordPress to the local dashboard;
- submit a fake application through the real form, and see the same `SQF-…`
  reference in the dashboard;
- check that a retry creates no duplicate;
- stop the dashboard, submit, restart it, and check that nothing is lost or
  duplicated.
