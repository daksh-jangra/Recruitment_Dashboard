# Talent pool wording and small tidy-ups

Date: 2026-12-07. Branch: `talent-pool-24-months` (from main after PR #19).
Nothing is committed yet. Local only, fake data only. Nothing was deployed.
Dashboard version 0.3.13, form plugin version 0.5.3.

## What changed

| # | Problem | Fix |
|---|---|---|
| 1 | Applicants who tick "keep my application on file" were told **12 months**, but the dashboard keeps them **24 months** (agreed in checkpoint 8) | Everything now says **24 months**: the form's tick box, the privacy note, the confirmation email, the applicant page, the PDF record and the field name in the back office. A new test checks they all match the dashboard's rule, so they cannot drift apart again |
| 2 | Home page showed leftover text "Saved filters will appear here (checkpoint 6)" | Quick links now list your own saved filters; each opens the list with that filter. With none saved it says how to save one |
| 3 | One intake test sometimes failed right after a rebuild | The test now waits until the dashboard has really picked up the changed setting (a web worker could put the old setting back in its memory) |
| 4 | Long dashes | None were found on the HR screen (code, screens, emails and stored data were all searched). The application form's browser tab showed one ("Apply – Sequoia"); it now uses a plain "-", and the confirmation tabs read "Application submitted: ..." |

The privacy note on the form now says "kept for 12 months after a decision,
or for 24 months if you tick the box above". It is still marked DRAFT until
HR approves it.

## Screenshots

In `design/screenshots/talent-pool-and-tidy/` (fake data):

| File | Shows |
|---|---|
| `01-home-saved-filter-links.png` | Home: Quick links with two saved filters (fake, created for this screenshot) |
| `02-form-24-months.png` | Form: the "24 months" tick box and the privacy note |

## Test results

All passing on the final build.

| Suite | Result |
|---|---|
| Dashboard unit tests (new: 24 months everywhere) | 132 passed |
| Dashboard intake (the once-unreliable test) | 79 passed |
| HR screen sign-in and blocking | 181 passed |
| Applications list and applicant page | 134 passed |
| Documents, scan and record | 155 passed |
| Stages and interviews | 215 passed |
| Emails, duplicates and saved filters | 76 passed |
| Sign-in and audit log | 97 passed |
| Clearing out old applications | 68 passed |
| Website to dashboard end-to-end | 54 passed |
| Local dashboard / WordPress checks | 52 / 20 passed |
| Form plugin (new: plain "-" in the page title) | 360 + 125 + 42 passed |

## To check

1. **24 months** is what applicants are now told. Only fake applications
   exist, so nobody was told 12 months for real.
2. **Saved filters on Home** are personal: each person sees only their own.
3. The sign-in lock-out is switched off on this laptop again; it is on for
   the real system.
