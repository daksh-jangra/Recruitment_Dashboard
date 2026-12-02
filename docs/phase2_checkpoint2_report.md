# Phase 2, checkpoint 2: dashboard tests on a real Frappe site

**Date:** 2026-12-02 · **Branch:** `phase2-frappe-stack` · **Data:** fake only, local only.

## Summary

- The local HR site is running. It has Frappe 15.128.0, ERPNext 15.127.0,
  HRMS 15.64.10 and our `recruitment_dashboard` app.
- A least-privilege ingest user exists, and there is a Job Opening for each of
  the 64 posts. Each Job Opening is named by the plugin's post ID, for example
  `tgt-math`.
- Two bugs in our app stopped it from working at all on a real site. Both are
  fixed:
  - Frappe could not install the app;
  - every application was refused with a server error.
- After those fixes, the core ingest flow works:
  - signed requests are accepted;
  - bad, old or altered requests are refused;
  - an exact resend returns the same application;
  - files are stored privately;
  - wrong file types and oversized files are refused;
  - the rate limit works.
- **The end-to-end security test has 35 passes and 13 failures.** The
  failures are real problems, listed below. The most serious:
  1. **Risk 1 is a real hole.** Any logged-in staff member, even one with no
     HR role, can see applicants' file records and **delete applicants'
     documents**. Our own permission hook causes this.
  2. **Risk 4 is real.** On every server error, Frappe writes the whole
     application (name, mobile, email, address) to its log file
     `logs/frappe.log`.
  3. **The "reference number" is the applicant's email address.** HRMS names
     each applicant record after its email, and our API copies that name into
     `reference_number`.
- **Recommendation: keep Frappe.** Every problem found can be fixed in our own
  app or by configuration, using hooks and functions that Frappe v15
  supports. None of them needs a change to Frappe itself. The evidence is
  below.

## What was set up

| Item | How | Re-run safe |
|---|---|---|
| Site `hr.localhost` with all four apps | `local-frappe/setup-site.sh` (`bench new-site … --install-app …`) | yes |
| Setup wizard completed with fake company "Sequoia Fitness (LOCAL)" | official `setup_complete()` | yes |
| HRMS public `/job_application` form switched off | `Web Form.published = 0` | yes |
| Role **Recruitment Ingest**: no Desk access; Job Applicant create + owner-only write; nothing else | Custom DocPerm | yes |
| User `wp-ingest@example.test`: Website User, only that role, no password, no API key | `seed/setup_site.py` | yes |
| 4 departments, 64 designations, 64 Job Openings named by post ID (not published on Frappe's `/jobs` page) | `Document.insert(set_name=post_id)` from `seed/positions.json` | yes |
| Background scheduler enabled | `bench enable-scheduler` | yes |

`seed/positions.json` is exported from the plugin's own
`SQF_Config::jobs()` (by `seed/export_positions.php`), so the two lists cannot
drift apart: 18 academic, 36 sports, 3 operations and 7 technology posts.

## Changes made during this checkpoint

| Change | Why |
|---|---|
| Added `applicant_qualification.py` and `applicant_experience.py` (standard empty controllers) plus a test that every app DocType has one | Frappe refused to install the app without them (`ImportError … applicant_experience`) |
| `api.py`: check `user_doc.api_key` instead of `user_doc.api_access` | In Frappe v15, `api_access` is only a section heading on the User form. Every request crashed with `AttributeError` (HTTP 500). |
| `compose.yaml` / `.env.example`: pass `RECRUITMENT_INGEST_HMAC_SECRET` (app server only) and `RECRUITMENT_INGEST_USER` from `.env` | The API reads them from the environment, as designed |
| New: `setup-site.sh`, `seed/`, `tests/test_ingest_e2e.py` | Reproducible site setup and the security test |

I did not change the ingest contract, the plugin, `permissions.py`, or any
other behaviour. Those changes wait for your decisions.

## How to run the tests

From the project root, with the stack running and `setup-site.sh` done:

```sh
python3 local-frappe/tests/test_ingest_e2e.py   # end-to-end + security (fake data)
local-frappe/verify.sh                          # stack safety and versions (41 checks)
python3 -m unittest discover -s dashboard-app/tests   # offline app tests (25)
sh wp-plugin/tests/run.sh                       # plugin (199 + 107), unchanged
```

Every test in `test_ingest_e2e.py` states the *required* behaviour. A FAIL
means a defect, not a broken test. Today's run: **35 passed, 13 failed**. The
other suites all pass.

The curl examples in `docs/ingest_api.md` were also run as written, against
Job Opening `yoga-teacher`:

| Case | Result |
|---|---|
| valid | HTTP 200, but `reference_number` was `candidate@example.invalid` |
| bad signature | 401 |
| stale replay | 401 |
| duplicate | 200, same answer |
| oversized | 413 |
| wrong MIME | 415 |

## Risk checks

### Risk 1: File permission hook can grant access. **Confirmed, serious.**

- **What Frappe 15.128.0 does:** `frappe/permissions.py`
  `has_controller_permissions` runs the File hooks in reverse order and
  **stops at the first answer that is not "no opinion"**. Our hook runs first
  and returns `True` for everyone except the ingest user. So Frappe's own File
  rule never runs. That rule is what limits private files to people who can
  see the attached applicant. The File role permission for "All" (every
  logged-in user) then allows read, write and delete.
- **Evidence:** a fake staff user with only the "Employee" role (a Desk user
  who cannot open Job Applicants):

  | Check | Frappe's own rule alone | With our hook |
  |---|---|---|
  | read / write / delete permission on an applicant's CV | no / no / no | **yes / yes / yes** |
  | `GET /api/resource/File/<id>` (file record) | — | **HTTP 200**, the record shows which applicant it belongs to |
  | `DELETE /api/resource/File/<id>` | — | **HTTP 202, CV deleted** |
  | download `/private/files/<name>` | — | 403. Frappe's download path calls its own rule directly. |
  | make the file public (`is_private = 0`) | — | 403. Frappe re-checks with its own rule. |
  | anonymous download | — | 403 |

- **Proposed fix (one line):** the hook returns `None` ("no opinion") for
  every user except the ingest user, so Frappe's rule decides. Add a test so
  this stays fixed.

### Risk 2: duplicate-submission race. **Confirmed. No duplicates, but wrong answers.**

- The database runs at `REPEATABLE-READ` (checked live). Six identical
  requests were sent at the same moment. Exactly **one** applicant was
  created, which is good. The other five got **HTTP 409** instead of 200 with
  the same reference.
- **Cause:**
  - Under REPEATABLE READ, the re-lookup after the clash cannot see the other
    request's newly saved row, so the code re-raises the error.
  - Separately, Frappe raises `UniqueValidationError` (not
    `DuplicateEntryError`) when the `submission_uuid` unique index clashes.
    The API does not catch that one at all.
- **Side effect:** the 409 message contains the applicant's email ("Job
  Applicant **…@example.test** already exists").
- **Impact:** the WordPress sender would see a failure and retry, so nothing
  is lost and nothing is duplicated. But a correct sender must not delete its
  copy on a 409. The contract should return 200 with the existing reference.
- **Proposed fix:**
  - catch both errors;
  - roll back, then look up again in a fresh transaction;
  - return the existing record;
  - never echo database messages.

### Risk 3: raw body available for the HMAC check. **Works.**

`frappe/app.py` `make_form_dict` calls `request.get_data()` before reading the
form, so the exact bytes are cached. Signed multipart requests verify
correctly, and a body changed after signing is refused (401).

### Risk 4: applicant data in logs. **Confirmed.**

- On every 5xx error, Frappe's `log_error_snapshot` writes a "Form Dict" line
  to `logs/frappe.log`. That line contains the **entire payload**: name,
  mobile, email and address.
- The Error Log table itself contained no applicant data. Developer mode is
  off, so tracebacks have no variable values. The nginx and gunicorn logs
  contained none either.
- Any 5xx triggers it, including our own deliberate 503 ("ingest user
  misconfigured") and the damaged-PDF crash below.
- **Proposed fix:**
  - remove the payload from `frappe.local.form_dict` as soon as the endpoint
    has read it;
  - turn any unexpected error into a fixed message with no applicant data;
  - keep the test that searches all log files for the fake data.

### Risk 5: "secrets never stored in code or the database." **Mostly met; one decision needed.**

| Secret | Where it lives | Meets the rule? |
|---|---|---|
| Ingest HMAC secret | `.env` → the app server's environment only. A full database dump was searched: not found. | Yes |
| Frappe database password | `sites/hr.localhost/site_config.json`, in the `sites` Docker volume. Frappe requires it there. | Yes (a file, not code or DB) |
| Encryption key | Frappe creates it in `site_config.json` the first time it stores a password-type field | Yes |
| Staff login passwords | stored as salted hashes in the database (`__Auth`) | Hashes, not readable secrets. Any login system does this. |
| Outgoing email password (if the dashboard sends email) | Frappe stores it **encrypted in the database** | **No.** Decide: accept encrypted-in-DB, use a mail relay that needs no stored password, or send no email |

The HMAC secret is visible to anyone who can run `docker inspect` on the
server. That's acceptable if only the administrator has Docker access.
Otherwise use a Docker secret file. `TODO(verify)` at go-live with the server
administrator.

### Risk 6: the remaining checks

| Check | Result |
|---|---|
| `frappe.cache` used as an object | **Works.** In v15 it is a module-level Redis object. The per-applicant-IP limit allowed 10 requests, then refused the 11th with 429. |
| Error → HTTP status via `http_status_code` | **Works.** 400, 401, 413, 415, 429 and 503 all came back as intended. |
| Rollback when a file fails after the applicant insert | **Half works.** The applicant row is rolled back. But **files already written stay on disk with no record**. After all test runs, the site has dozens of orphan PDFs and signatures. Cause: Frappe writes the file before its last checks. The API's clean-up skips any file whose content already exists elsewhere, and cannot see files whose record was never created. Proposed fix: run every file check (type, size, PDF parse and JavaScript scan) **before** inserting the applicant, then on any failure remove every file written by this request. |
| Request-size limits | **Works.** 20 MB of files (the form's maximum) is accepted. A body over 25 MiB is refused with 413. nginx allows 26 MB. Frappe's own limit defaults to 25 MiB (`max_content_length`). |

## Other findings

1. **HRMS public job form** at `/job_application` was open to anyone with no
   login, and created Job Applicant records directly. It is switched off now
   (404), and the setup script keeps it off. Production needs the same
   setting.
2. **Damaged PDF → HTTP 500.** Frappe parses every PDF to look for
   JavaScript. A PDF with a valid header and a broken body crashes that
   parser. It should be a 415. Today it is a 500, and through Risk 4 it puts
   applicant data in the log.
3. **Frappe's PDF JavaScript scan has a gap.** It catches JavaScript on a page
   (refused with 417), but **misses JavaScript in the document "open action"**,
   which was accepted. Proposed fix: our own stricter scan in
   `validate_upload` before saving.
4. **Long emails:** the form accepts emails up to 254 characters. HRMS stores
   them in a 140-character field, so longer ones are permanently refused
   (417), and the error message echoes the email. Align the limit at 140 in
   both the form and the API.
5. **Error replies can contain applicant data** (409 and 417 messages). The
   WordPress sender must never log response bodies.
6. **`submitted_at`** is set to the dashboard's receive time, not the form's
   submission time. With retries these can differ by hours.

## Contract vs outbox: mismatches and proposed fix

Checked against a real outbox record (`schema: sqf-outbox-v1`) and the code
of both sides.

| # | Mismatch (verified) | Proposed reconciliation |
|---|---|---|
| 1 | API sets `reference_number` = record name = **the applicant's email**. The applicant holds `SQF-YYMMDD-XXXXXX`. | Store the plugin's `reference` in `reference_number`, **and name the record by it** (`insert(set_name=reference)`). Emails then never appear in record names, URLs or replies. The reply returns `submission_uuid` + `reference`, and the sender deletes its copy only on an exact match. |
| 2 | No place for: current/expected CTC (LPA), notice period, talent-pool consent, fresher flag, total experience months, qualification `level`, job category, plugin submission time, form version | Add custom fields: `current_ctc_lpa` / `expected_ctc_lpa` (Float), `notice_period`, `talent_pool_consent` (Check), `is_fresher` (Check), `total_experience_months` (Int), `form_version`, `form_submitted_at` (kept apart from the received time). Child tables: qualification `level` (Select: class_x, class_xii, graduation, post_graduation, bed, ctet, additional); experience `current` (Check) and `total_months`. Job category comes from the Job Opening's department, so it isn't stored twice. |
| 3a | Address: contract = one string; outbox = line1, line2, city, state, PIN | Keep it structured: five fields, so HR can filter by city or state |
| 3b | `organization` vs `organisation` | Accept the outbox spelling |
| 3c | Experience dates: contract = full dates; outbox = `YYYY-MM` + `current` | Store months as `YYYY-MM` text (validated) + `current`. Don't invent a day of the month. |
| 3d | Top level: `candidate{…}`, `experiences`, `source_job_opening`, `declaration.text_version`; outbox: flat `full_name` …, `experience`, `job.id`, `declaration.version` | Accept the outbox shape (see the recommendation below) |
| 4 | Files: contract = `signature` + unnamed `documents`; outbox knows each slot | Multipart field names = slot names (`doc_cv`, `doc_photo`, `doc_marksheet`, `doc_degree`, `doc_bedctet`, `doc_experience`, `signature`). Put the CV in HRMS's built-in `resume_attachment` field. Record each file's slot, so HR sees "CV", "Photo", and so on. |
| 5 | Job Openings must exist | **Done.** 64 Job Openings named by post ID, so `job.id` is the Job Opening name. Accept a Job Opening that HR has since closed, because the applicant applied while it was open. |

**Recommendation for the contract: mostly change the dashboard; keep the
WordPress sender thin.**

- The dashboard accepts the outbox record (`sqf-outbox-v1`) as it is, with a
  strict allowlist of exactly those keys, and maps it to Frappe fields in
  Python, where it is unit-tested.
- The sender only packages `submission.json` and the files, named by slot,
  into a signed multipart request.
- Why:
  - one record format end to end, so nothing is lost in translation;
  - the least new PHP running on the (currently compromised) live server;
  - the mapping can be changed without touching WordPress.

Wait for your decision before changing either side.

## Frappe vs custom build

Each criterion from `docs/go_no_go.md`, with what the tests showed:

- **Can a supported release be installed and run?** Yes. The official Docker
  method, pinned versions, `verify.sh` 41/41.
- **Can it safely implement the record, statuses, private documents, roles
  and retention, without unsupported changes?** Yes, so far:
  - Private files are protected by Frappe itself. Downloads and making a file
    public both re-check with Frappe's own rule.
  - Roles and permissions work as documented.
  - The hole in Risk 1 is in **our** hook and has a one-line fix.
- **Can the WordPress integration be done safely?** Yes. Raw-body HMAC,
  replay protection, rate limits, size limits and private files all work on
  v15.
- **What it would take to fix every finding:**
  - our own code: `permissions.py`, `api.py`;
  - configuration: the web form setting, the scheduler;
  - supported hooks and APIs only: `insert(set_name=…)`, rollback, file
    checks.
  - No Frappe core change is needed.
- **What a custom build would add:** the HR screens, login, MFA, roles, audit
  history, file permissions and the PDF safety scan, all written and
  maintained from scratch by a 2–3 person team.

**Recommendation: keep Frappe.** `TODO(verify)` remains for later steps that
these tests did not cover: field-level hiding of date of birth and mobile, the
review workflow, the record PDF, and retention or deletion.

## Assumptions to verify

1. The fake staff user had the "Employee" role. Real staff roles (Interviewer,
   Auditor) are not designed yet. Risk 1 affects **every** logged-in user, so
   the conclusion doesn't depend on that choice.
2. Your Mac's Docker setup matches what the server administrator will use.
   This is not checked yet (go-live).
3. The `seed/positions.json` list is the plugin's list, which HR has not
   confirmed yet (`docs/positions_from_live_site.md`).
4. Accepting Job Openings that HR has closed is my proposal, not a decision.
5. The orphan files and log lines created by these tests contain fake data
   only. `docker compose down -v` in `local-frappe/` deletes all of it.
