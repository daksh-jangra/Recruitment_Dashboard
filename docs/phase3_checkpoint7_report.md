# Phase 3, checkpoint 7: Email sign-in codes and the audit log

Date: 2026-12-03. Branch: `phase3-checkpoint7` (from main after PR #13).
Nothing in this checkpoint is committed yet. Local only, fake data only.
Nothing was deployed.

## Summary

| Goal | Result |
|---|---|
| Two-step sign-in: password, then a 6-digit code by email | **Yes**, for every account, including Administrator |
| The code works once and only for 5 minutes | **Yes** |
| "Sign in with an email link" (it skipped the code) | **Switched off** |
| Locked for 10 minutes after 5 wrong tries | **Yes**, and recorded once in the audit log |
| Signed out after 8 hours | **Yes** (was 7 days) |
| Audit log screen (HR Admin, HR Manager, Auditor) | **Yes.** Sign-ins, failures, lock-outs, sign-outs, plus everything already recorded on applications |
| Applicants shown by reference number only | **Yes.** Names never appear |
| IP address shown | **Yes** |
| Nobody can change or delete audit entries | **Yes** (tested through the API) |
| Sign-in records kept 2 years | **Yes** (Frappe's default was 90 days) |
| Settings → HR team list (HR Admin) | **Yes** |
| Tests through the API | **Yes.** 97 new checks plus 5 new unit tests, all passing |

## How signing in works now

1. Type email and password on the normal sign-in page.
2. The page asks for a code. An email arrives within seconds:
   **"Login Verification Code from Sequoia HR"**, containing only the code.
3. Type the code. It works once, and only for 5 minutes.

There is no "remember this computer": every sign-in needs a new code. People
stay signed in for 8 hours.

**Wrong tries:** after 5 wrong passwords or codes in a row, the account is
locked for 10 minutes. HR Admin can see who is locked under Settings → HR
team.

## Who can do what (enforced by the server)

| | HR Admin | HR Manager | Interviewer | Auditor |
|---|---|---|---|---|
| Needs the email code to sign in | Yes | Yes | Yes | Yes |
| Audit log | Yes | Yes | No | Yes |
| Settings → HR team | Yes | No | No | No |
| Change or delete an audit entry | No | No | No | No |

## What the audit log shows

One table, newest first: **when, who, what, reference, details, IP address**.
It can be filtered by person, type of action, reference and dates.

| Type of action | Entries |
|---|---|
| Sign-in | Signed in, Signed out, Sign-in failed (wrong email or password / wrong or expired code), Account locked |
| Stage changes | Every stage move, with from and to |
| Personal details revealed | Every Reveal |
| Documents | Opened, downloaded, application record opened or created, held by virus scan |
| Notes | Note added |
| Interviews | Scheduled, changed, cancelled, feedback, decisions, invitations |
| Emails and duplicates | Emails sent, held, withdrawn; applied again |

- If someone tries to sign in with an address that has no account, the log
  shows "Unknown account". It never shows what they typed.
- The details never contain applicant names, contact details, the rejection
  reason or note text.

## Screenshots

In `design/screenshots/cp7/`:

| File | Shows |
|---|---|
| `01-sign-in-asks-for-email-code.png` | After the password, the sign-in page asks for the code |
| `02-mailpit-sign-in-code-email.png` | The code email in the fake mailbox |
| `03-hr-admin-audit-log.png` | Audit log as HR Admin (menu now has Audit log and Settings) |
| `04-hr-admin-audit-log-sign-ins.png` | One account: 5 failed sign-ins, then "Account locked" |
| `05-auditor-audit-log-one-applicant.png` | Auditor, filtered to stage changes |
| `06-hr-admin-settings-hr-team.png` | Settings → HR team, with one account locked |
| `07-hr-manager-menu-with-audit-log.png` | HR Manager's audit log (reveals) |
| `08-locked-account-sign-in-page.png` | What a locked person sees when signing in |

"Demo Locked (fake)" was a temporary fake account made only for these
pictures, and has been removed.

## What was built

- **Sign-in settings** (`hiring/setup.py`, applied on every update): two-step
  sign-in by email, code email named Sequoia HR, email-link sign-in off,
  lock-out, 8-hour sessions, sign-in records kept 730 days.
- **Audit log** (`hiring/audit.py`, new): reads the application history our
  app already keeps and Frappe's own sign-in records. Lock-outs are not
  recorded by Frappe, so our app adds one entry per lock.
- **Audit log screen** at `/hiring/audit`, in the menu for HR Admin, HR Manager
  and Auditor (as in the plan approved at checkpoint 1).
- **Settings → HR team** at `/hiring/settings`: name, email, role, email code
  required, last sign-in, and Active / Locked / Switched off.
- **Administrator's email:** Frappe installs the Administrator with
  `admin@example.com` and marks that address "never email". The code was
  silently dropped, so the Administrator could not sign in. Locally it is now
  `admin@example.test` (fake mailbox).
- **IP address on every new history entry** (stage changes, notes,
  documents, interviews…), so the audit log can show it. Before this, only
  reveals kept it. Older entries stay blank. The applicant page's history
  still never shows IP addresses.
- **Tests:** every test now signs in the real way, reading the code from the
  fake mailbox (`local-frappe/tests/signin.py`).
- Version 0.3.7.

## Test results

All passing, on the final build.

| Suite | Result |
|---|---|
| **New:** sign-in and audit log (`local-frappe/tests/test_hiring_signin_audit.py`) | 97 passed |
| Emails, duplicates and saved filters | 73 passed |
| Stages and interviews | 177 passed |
| Documents, scan and record | 154 passed |
| HR screen sign-in and blocking | 178 passed |
| Applications list and applicant page | 134 passed |
| Dashboard unit tests (5 new) | 115 passed |
| Dashboard ingest test | 77 passed (see note) |
| Local dashboard checks | 52 passed |
| Form plugin tests | 38 passed |
| Local WordPress checks | 20 passed |
| Website → dashboard end-to-end | 54 passed |

Every test now signs in with the emailed code, so these results also show
that two-step sign-in works everywhere.

**Note on the ingest test:**
- One run's rate-limit check failed: 11 applications from one address were
  all accepted. The limit counts per calendar minute, so 11 sends that
  straddle the turn of a minute are split between two counts. That's a
  weakness in the test, not a fault in the dashboard. The test now starts at
  the beginning of a minute.
- After that change, one run showed 4 failures that I didn't capture, so I
  can't say which checks they were.
- The test then passed cleanly 7 times in a row, including on the final build.

Problems found and fixed while building:
- **Session length:** the 8-hour limit wasn't applied at first. Frappe reads
  it from a second copy of the setting.
- **Lock-out timing:** Frappe locks only when wrong tries *exceed* the setting,
  so it's set to 4 to lock on the 5th.
- **Administrator:** the Administrator could not receive the code (see above).

### What the new test checks

`local-frappe/tests/test_hiring_signin_audit.py`:

- The settings above.
- For each HR role, a user without an HR role and the Administrator: the
  password alone gives no access; the code is asked for; the right code
  signs in.
- The code email: one email, to that person only, from Sequoia HR, only the
  code, no link or attachment.
- A code works once; a wrong code is refused and recorded; an expired code is
  refused; the code is valid for 300 seconds.
- Email-link sign-in: no button on the page; asking for a link sends nothing;
  a made-up link key does not sign in.
- Lock-out, with a temporary fake account: 5 wrong passwords, then even the
  right one is refused; the audit shows 5 failures and one "Account locked";
  the HR team list shows it as locked.
- Audit log: who may open it (page and API); a Reveal shows the person,
  reference and IP; the applicant's name never appears; sign-ins, sign-outs,
  wrong codes and unknown accounts (without what was typed); all filters;
  6 kinds of bad filter refused; GET only.
- Nobody, not even HR Admin, can change, delete or read entries directly
  through Frappe's own methods; the entries are unchanged afterwards.
- HR team list: HR Admin only; no secret fields.

### How to run it

```bash
python3 local-frappe/tests/test_hiring_signin_audit.py
```

## Assumptions and decisions to check

1. **Every account needs the code**, as Frappe does when two-step sign-in is
   switched on, not only the 4 HR roles.
2. **The email account becomes the key.** Anyone who gets into a staff
   member's email can get past both steps, so their work email should have
   its own two-step sign-in (set up with your email provider).
3. **If email stops working, nobody can sign in.** The fix then is on the
   server (a command run by whoever manages it), not in the dashboard. Worth
   keeping in mind for phase 4.
4. **Lock-outs also count by network address.** Frappe also counts wrong tries
   per internet address. In an office where everyone shares one address,
   5 wrong tries in a row by anyone (with no successful sign-in in between)
   lock everyone at that address for 10 minutes. A successful sign-in resets
   the count.
5. **HR Admin cannot unlock someone early.** The lock simply ends after
   10 minutes. An "Unlock" button can be added later.
6. **Adding people and changing roles** is still done by the system
   administrator, not from Settings. Planned for after phase 3 with the other
   Settings items.
7. **While a code is being entered, Frappe briefly keeps the password in its
   internal memory store** (up to 5 minutes, inside the server, not reachable
   from outside). This is how Frappe's two-step sign-in works; we don't change
   Frappe.
8. **The Administrator's real email address** is set in phase 4. Locally it is
   `admin@example.test`.
9. **The code email's wording** is Frappe's ("Enter this code to complete
   your login"). Changing it means overriding Frappe's email; left as is.
10. **The sign-in page is Frappe's**, with the ERPNext logo (the open question
    from checkpoint 2). Not changed here.
11. **The audit log has no download** (as agreed).
12. **A locked person sees a pop-up** "Your account has been locked and will
    resume after 600 seconds", plus "Something went wrong." on the button.
    Both texts are Frappe's own; we don't change Frappe's sign-in page.
13. **The IP address shown locally is always 172.21.0.1** (the Docker
    network). On the real server it will show people's real addresses only
    if the web server passes them on correctly. That's a phase 4 set-up item.
14. **Application history is never deleted** by this checkpoint. Checkpoint 8
    (clearing out old applications) has to decide what happens to the history
    of a deleted application.

## Try it

1. Go to http://127.0.0.1:8090/login and sign in as `hr.admin@example.test`.
2. Open http://127.0.0.1:8025 (fake mailbox), copy the 6-digit code, type it.
3. Open **Audit log** in the menu, and **Settings** for the HR team.
