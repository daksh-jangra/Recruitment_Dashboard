# Phase 3, checkpoint 2: sign-in and the HR screen's frame

Date: 2026-12-02. Branch: `phase3-checkpoint2` (from `main`). Nothing
committed yet. Local only, fake data only. Nothing was deployed.

## Summary

HR staff now sign in on the normal sign-in page and land on **our own HR
screen at `/hiring`**, not on Frappe's Desk.

| Goal | Result |
|---|---|
| HR screen at `/hiring`, using Frappe's sign-in | **Yes.** Signed-out visitors are sent to sign in and come back to the page they asked for |
| 4 HR roles | **Yes.** Hiring Admin, Hiring Manager, Hiring Interviewer, Hiring Auditor (shown as HR Admin, HR Manager, Interviewer, Auditor) |
| Desk and everything unrelated blocked for HR roles | **Yes, on the server.** 22 kinds of request tested per role, all refused |
| Home with real counts | **Yes.** Counts come from the database and the test checks them against it |
| Permission tests through the API | **Yes.** 178 checks, all passing |

Applications, Interviews, Settings and Audit open but say **"Coming soon"**.
They arrive in later checkpoints.

## Screenshots

In `design/screenshots/cp2/`:

| File | Shows |
|---|---|
| `01-login.png` | Sign-in page, restyled and named "Sequoia HR" |
| `02-hr-admin-home.png` | HR Admin: Home with real counts; menu Home, Applications, Interviews, Settings |
| `03-hr-manager-home.png` | HR Manager: same Home, no Settings in the menu |
| `04-interviewer.png` | Interviewer: goes straight to "My interviews" (no Home, no applications) |
| `05-auditor-home.png` | Auditor: Home; menu Home, Applications, Audit log |
| `06-hr-admin-settings-placeholder.png` | A "Coming soon" screen |
| `07-manager-blocked-from-settings.png` | HR Manager typing the Settings address: refused |
| `08-hr-admin-blocked-from-desk.png` | HR Admin typing `/app` (Desk): refused |
| `09-hr-manager-home-phone.png` | Home on a phone-sized screen |

## What was built

1. **Roles.** The 4 roles are created automatically when the app is installed
   or updated. None of them can open Desk. Frappe already has roles called
   "HR Manager", "Interviewer" and "Auditor" that *do* open Desk, so ours use
   the "Hiring …" names and only the screen shows the short names.
2. **A gatekeeper on every request.** For anyone with an HR role, the server
   allows only: the HR screen, its own data calls, sign-in/sign-out, password
   change, and style/script files. Everything else (Desk, Frappe's general
   data API, file uploads, private files, other portal pages, the website's
   delivery endpoint) gets "not permitted". This is enforced by the server,
   not by hiding links.
3. **Each screen checks the role again.** An Interviewer typing the
   Applications address, or an HR Manager typing Settings, is refused even
   though the gatekeeper lets `/hiring/...` addresses through.
4. **Home.** The counts by stage, "needs attention" list, today's interviews
   and the per-post table, from the approved mockup. Only counts, names of
   posts and references are sent to the screen: no applicant emails, phone
   numbers or other personal details (tested).
5. **Stage field.** Every application now has a stage, starting at "New".
   The 230 existing fake applications were set to "New".
6. **Sign-in page.** Restyled to match the HR screen, named "Sequoia HR",
   and self sign-up is switched off.
7. **5 fake test accounts** (one per role plus one with no role) on
   `example.test` addresses. Their password is `HIRING_TEST_PASSWORD` in the
   gitignored `local-frappe/.env`. To copy it:

   ```sh
   grep '^HIRING_TEST_PASSWORD=' local-frappe/.env | cut -d= -f2- | tr -d '\n' | pbcopy
   ```

## A real problem the tests found and fixed

**The page's anti-forgery token was empty**, and Frappe **skips** its
anti-forgery check while a session has no token. So right after sign-in, a
malicious website could have made a signed-in HR user's browser send
requests. The screen now creates the token when it opens. A new test proves
a request with a wrong token is refused and the user stays signed in.

## Test results (all passing)

| Suite | Result |
|---|---|
| New: HR screen permissions (`local-frappe/tests/test_hiring_access.py`) | 178 passed |
| Dashboard unit tests (16 new for the HR screen rules) | 74 passed |
| Dashboard ingest test | 77 passed |
| Local dashboard checks (`local-frappe/verify.sh`) | 41 passed |
| Form plugin tests | all passed |
| Local WordPress checks | 20 passed |
| Website → dashboard end-to-end | 54 passed |

### What the permission test checks, for each role

- Sign-in lands on `/hiring`; the menu has exactly the right items.
- Each screen opens (200) or is refused (403) as planned; unknown addresses
  give 404.
- Home's data call works for roles with Home and is refused for the
  Interviewer; its counts match the database; it contains no personal details.
- 22 blocked requests, including Desk, Frappe's data API (old and new
  versions), file upload, a real private CV file, the delivery endpoint, and
  sneaky forms such as `?cmd=...` and `/hiring/../app`.
- Wrong anti-forgery token refused; sign-out ends the session.
- A signed-in user with no HR role cannot open the HR screen or Desk.
- The Administrator can still open Desk and private files.

### How to run it

With the local dashboard running:

```sh
local-frappe/setup-site.sh
```

```sh
python3 local-frappe/tests/test_hiring_access.py
```

## Small changes outside the HR screen

- `local-frappe/image/Dockerfile`: removed the `# syntax=docker/dockerfile:1`
  line. With it, every build first asked Docker Hub for a helper image, and
  the build hung for over 10 minutes waiting on the Mac's credential helper.
  Docker's built-in version supports everything the file uses.
- `local-frappe/init-env.sh`: now adds settings that are new in
  `.env.example` (like the test password) to an existing `.env`, with random
  values. Existing values are never changed.
- `local-frappe/verify.sh`: the app version check now compares with the
  version in this folder instead of a fixed number (the app is now 0.3.0).

## Assumptions and decisions to check

1. **Home counts include all fake test applications**, all at "New" (252 in
   the screenshots: 230 seeded plus 22 from the end-to-end test).
2. **"Needs attention" rules**: "under review for more than 3 days" and
   "shortlisted without an interview". Interview counts are 0 for now, as
   interviews arrive in checkpoint 5.
3. **Week = Monday to Sunday**, in the site's time zone.
4. **The sign-in page is restyled with colours and fonts only.** Its layout
   and wording are Frappe's own, including the ERPNext logo, the "Home" bar at
   the top and a **"Login with Email Link"** button (sign-in by emailed link,
   no password). Should I switch the email-link option off and replace the
   logo in a later checkpoint? Both are settings, not code changes. A fully custom sign-in page would mean
   replacing a Frappe page, which I avoided. The 6-digit sign-in code (2FA)
   comes in checkpoint 7.
5. **Other website pages** (contact, about, `/me`, etc.) are refused for HR
   accounts. Signed-out visitors still see what Frappe shows by default; the
   live job site is WordPress, not this.
6. **The "Not permitted" page is Frappe's own** (with its "Get updates" box
   and "Powered by ERPNext"). HR staff only see it if they type an address
   they are not allowed to open.
7. **On a phone**, the menu becomes a row at the top that scrolls sideways,
   and the per-post table scrolls inside its box, as in the mockups.
8. **No web fonts are downloaded**; the screen uses the computer's own fonts.
   Downloading a font would need your approval.
9. **Administrator is not limited** by the gatekeeper, so it can still fix
   things in Desk. HR accounts should never be given System Manager.
10. **A user with an HR role plus a Desk role** would still be limited to the
   HR screen. I think that is safest; tell me if someone needs both.
11. TODO(verify): the restyled sign-in page depends on Frappe's page structure
   in 15.128.0; a Frappe upgrade could change how it looks (not how it works).
