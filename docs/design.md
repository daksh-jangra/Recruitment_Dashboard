# HR application-review system: design (as built)

**Status: describes what was built in phases 1 to 3 and the follow-up work
(PRs #1 to #25) plus the phase 4 checkpoint 1 to 3 fixes and the compact form
layout, the first dashboard changes of 2026-12-09 and the HR interview notice
of 2026-12-10. Dashboard app 0.3.19, form plugin 0.6.0. Updated
2026-12-10.** Production is still NO-GO; see `docs/go_no_go.md`.

The detailed reports are the source for each part: `docs/application_form.md`
and `docs/ingest_api.md` (form and delivery), `docs/phase3_checkpoint1_plan.md`
to `docs/phase3_checkpoint8_report.md` (HR screen), and the follow-up reports
(`boss_form_changes_report.md`, `review_fixes_report.md`,
`small_fixes_report.md`, `talent_pool_and_tidy_report.md`,
`standard_cv_report.md`).

## Parts of the system

```text
Applicant's browser
       |
       v
WordPress (seqfast.com) + our plugin "sqf-application-form" (wp-plugin/)
       |  saves each application in a private outbox, then sends it
       |  HTTPS only in production; HMAC-signed; retried on failure
       v
Frappe v15 + HRMS + our app "recruitment_dashboard" (dashboard-app/)
       |-- our own HR screen at /hiring (HR staff never use Frappe's Desk)
       |-- MariaDB, Redis, background workers and scheduler
       |-- ClamAV virus scanner
       |-- private document storage and application record PDFs
       v
Email (applicant emails, sign-in codes, interview invitations)
```

Pinned versions: Frappe v15.130.0, ERPNext v15.128.0, HRMS v15.64.11 (see
`local-frappe/README.md`). Locally everything runs in Docker Compose:
`local-wp/` (WordPress 6.8.5, PHP 8.0, 127.0.0.1:8080) and `local-frappe/`
(site `hr.localhost`, 127.0.0.1:8090, fake mailbox Mailpit at 127.0.0.1:8025).
Only loopback ports are published; the database, Redis and internal ports are
not.

## Configuration and secrets

- Local secrets are in gitignored `.env` files; test values are fake.
- WordPress reads its settings from `wp-config.php` constants:
  `SQF_DASHBOARD_INGEST_URL`, `SQF_INGEST_HMAC_SECRET`, `SQF_OUTBOX_DIR`,
  `SQF_DELIVERY_ALERT_EMAIL` and, behind a proxy, `SQF_TRUSTED_PROXIES`.
  `SQF_INGEST_ALLOW_HTTP` is for local Docker only and must never be set in
  staging or production.
- The dashboard reads its settings from environment variables, not the
  database: `RECRUITMENT_INGEST_HMAC_SECRET`, `RECRUITMENT_INGEST_USER`,
  `RECRUITMENT_CLAMAV_ADDRESS`, `RECRUITMENT_MAX_REQUEST_BYTES` (default
  45 MiB) and `HIRING_CONTACT_EMAIL` (the HR address shown in applicant
  emails; fake `hr@example.test` for now). A test checks the HMAC secret is
  not in the database or `site_config.json`.
- Frappe's own site credentials (database password, encryption key) stay in
  `site_config.json`, as Frappe requires.
- No applicant personal details in logs or emails (tested).

## The application form (WordPress)

- Shortcode `[sqf_application_form]`. Applications are matched to jobs by job
  **ID** (for example `head-coach-archery`), never by title. `?job=<id>`
  preselects a post. The plugin's job list and the dashboard's
  (`local-frappe/seed/positions.json`) must stay identical; the plugin tests
  check this.
- Job titles use a normal " - ". The form switches off WordPress's dash and
  quote "prettifying" inside the form only.
- Fields: personal details, Class X, Class XII, Graduation, Post Graduation,
  B.Ed., CTET, up to 5 additional qualifications, up to 10 jobs, current CTC,
  notice period, declaration with signature (drawn or uploaded), and a
  talent-pool tick box ("keep on file for 24 months"). No Aadhaar anywhere.
- Compact layout (manager's changes, 2026-12-09; form version
  `form-spec-2026-12-09`):
  - The form uses the full page width. Personal details sit 3 per row; the
    address is line 1, line 2 and city, then state and PIN; salary and the
    CV and photo uploads sit 2 per row. Phones show one field per row.
  - Qualifications are one table: Qualification, Degree / Stream, School /
    College / University, Year of passing (a list), Percentage / Grade,
    Certificate ("Attach"). 10th, 12th and Graduation are fixed rows; B.Ed.
    and CTET rows show for teaching posts; the Post graduation row shows only
    for posts that require it. "+ Add qualification" adds up to 5 rows, each
    with a list (Diploma, Post graduation, M.Phil., Ph.D., Certificate course,
    Other) and a typed degree; both are sent together as the qualification
    name, for example "M.Sc. Maths (Post graduation)".
  - Work experience is one table: Designation, Organisation, From, To (with
    "Currently working here"), Proof. 2 rows shown, "+ Add experience" up to
    10. The fresher tick hides the table.
  - Removed: Subjects (12th keeps a Stream box, CTET a Paper box, both
    optional), Post held, Expected CTC and the typed name in the declaration
    (the full name is sent in its place). Father's / Husband's name is now
    optional.
  - Without JavaScript every row is shown and the form still works.
  - What the form sends keeps format `sqf-outbox-v1`: removed fields are
    sent empty or left out, and the dashboard (0.3.17 or later) accepts both
    the old and the new form. Deploy the dashboard before the plugin.
  - TODO(verify) Divi: the page's row must be set to full width in the Divi
    builder for the form to use the whole page.
- Uploads: CV, photo, signature, and a proof under each qualification and each
  job. Each file up to 5 MB, up to 25 files, 40 MB in total. The web server
  therefore needs `post_max_size` about 45M and `max_file_uploads` at least 25.
- Limits: 5 accepted applications per IP address per hour, and 20 tries per
  hour (IPv6 counted per network).
- Each accepted application is saved in a private outbox outside the web root
  (format `sqf-outbox-v1`) and then sent to the dashboard. Failed sends are
  retried with growing delays (up to 15 tries, about 45 hours). Refused ones
  stay for a manual resend under Tools > Application delivery and are deleted
  30 days after failing. `SQF_DELIVERY_ALERT_EMAIL` is emailed when a delivery
  fails.

## Delivery to the dashboard (ingest)

Described in full in `docs/ingest_api.md`. In short:

- One signed request per application: HMAC-SHA256 over the timestamp and the
  exact request body; older than 5 minutes is refused.
- A repeated application (same submission ID) returns the existing reference
  and is not stored twice.
- Only known fields are accepted. Every file is checked by its real content
  (PDF, JPEG, PNG only), PDFs with scripts or encryption are refused, and
  each file must match its size and SHA-256 fingerprint.
- Same person, same post: kept once; the applicant is emailed their earlier
  reference. Re-applying is allowed after a rejection 6 or more months ago.

## The HR screen (/hiring)

Our own simple screen on top of Frappe. Frappe's Desk is only for the
Administrator; every HR role is refused there on the server.

### Roles

| | HR Admin (HR) | HR Manager (Boss, admin manager) | Interviewer | Auditor |
|---|---|---|---|---|
| Menu | Home, Applications, Interviews, Audit log, Settings | Home, Applications, Interviews, Audit log | Interviews | Home, Applications, Audit log |
| Personal details | Yes (view recorded) | Yes (view recorded) | No | No |
| Salary | Yes | Yes | No | No |
| Stage buttons | Yes | Yes | No | No |
| Undo a rejection | Yes | No | No | No |
| Schedule interviews, decide after them | Yes | Yes | No | No |
| Sit on a panel, give feedback | Yes | Yes | Own candidates, 30 days | No |
| Open documents | Yes | Yes | Own candidates: CV, certificates | List only |
| New application record version | Yes | No | No | No |
| Delete an application on request | Yes | No | No | No |
| Settings (HR team, deletion log) | Yes | No | No | No |

### Screens

- **Home**: counts per stage and quick links to the person's saved filters.
- **Applications**: stage tabs with counts, search, filters (post, teaching
  qualifications, experience, date applied, talent pool), sorting, 25 per
  page, up to 20 personal saved filters.
- **Applicant page**: candidate, personal details (shown straight away to HR
  Admin and HR Manager since 2026-12-09, no Reveal button; "Personal details
  viewed" recorded once per person, applicant and day, with the IP address;
  no limit), qualifications, experience,
  salary, documents, declaration, notes, history, "Also applied for", stage
  buttons, **Standard CV** button and **Previous / Next** through the list.
  Stage buttons, and Select / Next round / Reject on the Interviews page, all
  share the plain style of "On hold" (2026-12-09).
- **Standard CV** (`/hiring/applications/<reference>/cv`): one printable page
  with experience, education, CTET, B.Ed. and salary (no salary for the
  Auditor).
- **Document viewer**: files shown in the browser, never as web pages; every
  view and download recorded.
- **Interviews**: Upcoming, Waiting for feedback, Waiting for decision, Past.
- **Audit log** and **Settings** (HR team list, deletion log, clearing out old
  applications).

### Stages

New, Under review, Shortlisted, Interview, Selected, Offer sent, Joined,
Rejected, On hold.

- Opening a New application moves it to Under review automatically.
- Buttons: Under review > Shortlisted; Selected > Offer sent > Joined.
  Interview is reached only by scheduling the first interview; Selected by
  the decision after an interview.
- Reject and On hold are available from every open stage. Reject needs a
  reason ("Other" needs details); the reason is never sent to the applicant.
- "Back" returns an On hold applicant to the earlier stage. HR Admin can undo
  a rejection, with a reason.
- Two people pressing at once: exactly one move happens.
- HRMS's own status is kept in step (Open, Hold, Rejected, Accepted).

### Interviews

Round, type, date and time (a start time that has already passed is
refused), panel, place. Each panel member gets one email
with a calendar file; reminders 1 day and 1 hour before (one reminder if
under an hour away; none if the invitation itself went out inside that time,
agreed 2026-12-08; the hour reminder says the minutes left). HR notice
(manager, 2026-12-10): every HR Admin who is not on the panel gets a plain
email (same details, a link to the applicant, no calendar file, no reminders)
when an interview is scheduled, changed or cancelled, by anyone, themselves
included; also when "send invitation" is unticked. A cancellation held after
a rejection holds this notice too, and an undo withdraws it. Feedback: 1 to 5 per skill, recommend or not, comments,
once, and only from the interview's start time. Panel members see each other's
feedback on their own interviews; HR Admin and HR Manager on a panel get a
"Give feedback" button like the Interviewer. Once the interview has started:
Select, Next round or Reject (agreed 2026-12-08: neither feedback nor a
decision before the start time).

### Documents and the application record

- Every upload is scanned by ClamAV. A file that fails is held and cannot be
  opened. Hidden photo details (camera, location) are removed from JPEG and
  PNG files; PDFs are kept exactly as uploaded.
- Files are stored privately with random names (for example
  `SQF-261202-DT0001-cv.pdf`); the applicant's own file name is never used.
- An A4 **application record PDF** (template `record-v1`) is created after the
  scan, with personal details masked and a SHA-256 fingerprint checked every
  time it is opened. HR Admin can create a new version (v2, v3 ...); earlier
  versions are never changed.

### Applicant emails

Sent by the dashboard as "Sequoia HR", with "please do not reply" and the HR
contact address. Only the post, the reference number and what happens next;
never personal details or the rejection reason.

| Email | When |
|---|---|
| Application received | When the application reaches the dashboard |
| Shortlisted | HR presses Shortlist with the email box ticked |
| Not selected | 2 hours after Reject with the box ticked; undoing the rejection stops it |
| Offer | HR presses Offer sent with the box ticked |
| Already applied | Someone applies again for the same post |

### Sign-in and audit log

- Password, then a 6-digit code by email, valid once for 5 minutes, for every
  account including Administrator. "Sign in with an email link" is off.
- Locked for 10 minutes after 5 wrong tries (reply code 429, "Too many
  requests"). **Locally this lock-out is
  switched off by hand** (`allow_consecutive_login_attempts = 0`); the app
  turns it back on at every migrate.
- Signed out after 8 hours. Sign-in records kept 2 years.
- The audit log records sign-ins, failures, lock-outs, stage moves, personal details viewed,
  document views, notes, interviews, emails and deletions. Applicants appear
  by reference number only. Nobody can change or delete an entry.

### Clearing out old data (retention)

| Application | Deleted |
|---|---|
| Rejected | 12 months after the rejection |
| Rejected, agreed to the talent pool | 24 months after the rejection |
| Joined | Never |
| Still being decided | Never automatically; listed after 12 months |
| Failed WordPress delivery | 30 days after failing (on WordPress) |

Runs every night. HR Admin can delete an application when the applicant asks
(type the reference twice, reason "Applicant asked" or "Other"). Nothing is
left behind; the history keeps only the reference number.

### Backups

Our own backup feature was dropped (manager's decision, 2026-12-04). We rely
on the hosting company's server backups. Before go-live the hosting company
must confirm in writing how often, how long kept and where, and one restore
must be tested. TODO(verify): hosting company and terms.

## Acceptance sequence

Run locally with fake data only, after `local-frappe` and `local-wp` are
running and connected (`local-wp/connect-dashboard.sh`). Steps 1 to 10 are
covered by the automated tests named; steps 11 and 12 are checked by hand on
the screen.

1. **Stacks healthy.** `local-frappe/verify.sh` and `local-wp/verify.sh` pass.
2. **Form works and is safe.** `sh wp-plugin/tests/run.sh` passes (includes
   the job list matching the dashboard's).
3. **One application, end to end.** `python3 e2e/test_wp_to_dashboard.py`:
   submit on the form, it arrives once, files match, no applicant data in
   either log.
4. **Same application sent again** is not stored twice; **dashboard down**,
   then back: delivered once, nothing lost. Covered by step 3's test and
   `python3 local-frappe/tests/test_ingest_e2e.py`.
5. **Roles.** `python3 local-frappe/tests/test_hiring_access.py`: each role
   reaches only its own screens; Desk refused for HR roles.
6. **Applications list, applicant page, personal details, Standard CV, Previous /
   Next.** `python3 local-frappe/tests/test_hiring_applications.py`.
7. **Documents, virus scan, record PDF and new version.**
   `python3 local-frappe/tests/test_hiring_documents.py`.
8. **Every stage, interviews, feedback, decisions.**
   `python3 local-frappe/tests/test_hiring_interviews.py`.
9. **Applicant emails, duplicates, saved filters.**
   `python3 local-frappe/tests/test_hiring_emails.py`.
10. **Sign-in code, lock-out, audit log; clearing out old data.**
    `python3 local-frappe/tests/test_hiring_signin_audit.py` (switch the
    lock-out on first, then off again) and
    `python3 local-frappe/tests/test_hiring_retention.py`. Also
    `python3 -m unittest discover -s dashboard-app/tests` and
    `php ops/test_wp_connectivity_test.php`.
11. **By hand, one walk-through on the screen.** Apply on
    http://127.0.0.1:8080 with fake data and a few proofs; sign in to
    http://127.0.0.1:8090/hiring as HR Admin with the code from Mailpit; find
    the application (personal details show); open a document and the record PDF; open the
    Standard CV and Print; Shortlist (email ticked); schedule an interview;
    give feedback as the Interviewer; Select; Offer sent; Joined. Check each
    applicant email in Mailpit, and the audit log.
12. **By hand, the other paths.** Reject one applicant (check the "Not
    selected" email is held 2 hours), undo the rejection as HR Admin, put one
    On hold and back, and delete one on request.

Then the security review (phase 4 checkpoint 2) and the HR acceptance
checklist (checkpoint 3) run before any production planning.

## Open points for going live

- Server (129, 170 or 171), its OS and RAM. TODO(verify)
- Domain for the HR screen and its HTTPS certificate. TODO(verify)
- Email provider, SPF/DKIM, and the HR contact address for applicant emails.
  TODO(verify)
- The alert address for failed deliveries. TODO(verify)
- Hosting company backup terms and a tested restore. TODO(verify)
- The live WordPress site confirmed clean or rebuilt before the form is
  installed there.
- Live PHP limits raised to `post_max_size` 45M and `max_file_uploads` 25 or
  more (12M today).
- Who maintains the system after handover.
