# Phase 3, checkpoint 8: Clearing out old applications

Date: 2026-12-04. Branch: `phase3-checkpoint8` (from main after PR #15).
Nothing in this checkpoint is committed yet. Local only, fake data only.
Nothing was deployed.

**Backups were dropped** from this checkpoint on 2026-12-04 (your manager
said to leave them; the hosting company's server backups are relied on).
They can be added later.

## Summary

| Goal | Result |
|---|---|
| Rejected applications deleted 12 months after the rejection | **Yes**, every night, automatically |
| Talent pool: deleted 24 months after the rejection | **Yes** |
| Undecided applications over 12 months: only listed | **Yes.** Never deleted automatically |
| People who joined: never deleted | **Yes**, not automatically and not on request |
| HR Admin can delete an application when the applicant asks | **Yes.** Type the reference, choose a reason, type the reference again |
| Reasons: "Applicant asked" or "Other" | **Yes.** No free text, so no personal data in the log |
| Nothing left behind (files, notes, interviews, emails...) | **Yes**, checked by the tests |
| No recycle bin; applicant not emailed | **Yes** |
| History kept, with the reference number only | **Yes.** Plus one "Application deleted" entry |
| Deletion log (Settings, HR Admin only) | **Yes** |
| Audit log shows deletions | **Yes**, new filter "Deleted applications" |
| Only HR Admin, checked by the server | **Yes.** Tested through the API for every other role |
| Tests | **68 new checks** plus 4 new unit tests, all passing |

## How it works

### Every night
The dashboard looks for rejected applications whose time is up:

| Application | Deleted |
|---|---|
| Rejected, no talent pool | 12 months after the rejection |
| Rejected, agreed to the talent pool | 24 months after the rejection |
| Joined | Never |
| Still being decided (New, Under review, Shortlisted, Interview, Selected, Offer sent, On hold) | Never automatically. Listed after 12 months |

The clock starts on the day the application was moved to **Rejected**. If a
rejection is undone and redone later, the clock starts again.

### On request
1. **Settings → Clearing out old applications → Delete an application on request.**
2. Type the reference number, choose the reason, press **Find application**.
3. The screen shows the post, stage and date applied (no name), so HR can
   check it is the right one.
4. Type the reference number again and press **Delete permanently**.

Someone who joined cannot be deleted; the screen says why.

### What is deleted
The application, its qualification and job rows, every file (CV, photo,
proofs, signature, application record PDFs, files held by the virus scan),
notes, interviews and interview feedback, queued emails, and Frappe's own
comments and change records about it.

### What is kept
Every history entry (stage changes, reveals, documents opened…) stays in
the audit log under the reference number, without the applicant's name, and
without the free-text rejection reason. One more entry is added:
"Application deleted", with when, why and by whom ("Automatic clean-out" for
the nightly job).

## Screenshots

In `design/screenshots/cp8/`:

| File | Shows |
|---|---|
| `10-settings-clearing-out-old-applications.png` | Settings: due tonight, undecided over 12 months, delete on request, deletion log |
| `11-delete-on-request-confirm.png` | After "Find application": the check box to type the reference again |
| `12-audit-log-deleted-applications.png` | The audit log filtered to "Deleted applications" |

All references shown are fake applications made for these pictures.

## What was built

- **`hiring/retention.py`** (new): finds what is due, deletes one
  application and everything it owns, and the nightly job.
- **Nightly job** in `hooks.py` (Frappe's "daily_long", on the long queue).
  Up to 200 applications a night; the rest wait for the next night.
- **Three server methods**, HR Admin only: the overview, the check before
  deleting, and the deletion (POST only).
- **History entries** get a reference-number field, filled in when an
  application is deleted.
- **Settings screen** section and the audit log filter.
- Version 0.3.9.

## Test results

All passing, on the final build.

| Suite | Result |
|---|---|
| **New:** clearing out old applications (`local-frappe/tests/test_hiring_retention.py`) | 68 passed |
| Sign-in and audit log (updated for the new filter) | 97 passed |
| Emails, duplicates and saved filters | 76 passed |
| Stages and interviews | 177 passed |
| Documents, scan and record | 154 passed |
| HR screen sign-in and blocking | 178 passed |
| Applications list and applicant page | 134 passed |
| Dashboard unit tests (4 new) | 126 passed |
| Dashboard ingest test | 77 passed |
| Local dashboard checks | 52 passed |
| Form plugin tests | 290 + 123 + 38 passed |
| Local WordPress checks | 20 passed |
| Website → dashboard end-to-end | 54 passed |

**First run:** the sign-in and audit test failed once, because it expected 7
action types in the audit filter and there are now 8. The test was updated
and passed. One bug was found and fixed while building: files were removed
from the database but stayed on disk; the new test caught it.

### What the new test checks
- Six fake applications: rejected 13 months ago, talent pool 13 months,
  talent pool 25 months, rejected 11 months, joined 30 months, undecided 13
  months. Only the right two are deleted; the undecided one is only listed.
- Nothing is left: application, rows, File records, files on disk, files
  held by the virus scan, documents, notes, records, interviews, submitted
  feedback, interviewer rows, change records, queued emails and their
  recipients, comments, and no recycle-bin copy.
- A file shared with another application (same content) stays on disk.
- History rows: all kept, reference only, no applicant link, no reason, no
  name or email; one "Application deleted" entry each.
- The audit log still shows the history by reference.
- On request: HR Manager, Interviewer, Auditor, a user without an HR role and
  a guest are refused (list, check and delete); GET is refused; no reason, a
  made-up reason, a wrong second reference, an unknown or malformed
  reference, and someone who joined are all refused; then HR Admin's
  deletion works, is logged with person and IP address, and a second
  attempt answers "not found".

### How to run it
```bash
python3 local-frappe/tests/test_hiring_retention.py
```

## Assumptions and decisions to check

1. **Deleted means gone for good.** With no backups of our own, a deleted
   application cannot be brought back. The hosting company's backups may
   still hold a copy until those backups expire.
2. **The hosting company's backups must include the dashboard**: its
   database and its files folder. Ask them how many days back they can
   restore. (Phase 4 checklist.)
3. **The nightly job runs once a day, around midnight server time**, not at
   an exact hour. Frappe decides the time.
4. **The form's privacy wording** says data is kept "for 12 months after a
   decision, or longer only if you tick the box", and the talent pool box
   says "12 months". 24 months for the talent pool means 12 + 12. The privacy
   text is still marked DRAFT and should be approved by HR.
5. **HR Manager and Auditor see "Application deleted" entries** in the audit
   log (reference and reason only, as for every other action). The deletion
   list in Settings is HR Admin only.
6. **A reference in the audit log for a deleted application** opens a "not
   found" page, as expected.
7. **Applications before the SQF reference numbers** (old test records
   without a reference) follow the same nightly rules, but cannot be deleted
   on request, because the screen asks for an SQF reference.
8. **If one application fails to delete at night**, the others still go
   ahead; the failure is logged with the reference only, and it is tried
   again the next night.
9. **The sign-in lock-out is still switched off on this laptop** (as you
   asked); it comes back on with the next rebuild and is on for the real
   system.

## Try it

1. Sign in at http://127.0.0.1:8090/login as `hr.admin@example.test`, with
   the code from http://127.0.0.1:8025.
2. Open **Settings** and scroll to **Clearing out old applications**.
3. Two fake applications are due tonight, one is undecided, and the
   deletion log already has four entries.
