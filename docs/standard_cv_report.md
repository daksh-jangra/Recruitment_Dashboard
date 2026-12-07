# Standard CV and Previous / Next

Date: 2026-12-07. Branch: `standard-cv` (from main after PR #20).
Local only, fake data only. Nothing was deployed. Dashboard version 0.3.14.

## What was asked

Every applicant's CV has a different layout, which makes going through many
applicants slow. The idea agreed on: a **Standard CV** with the same layout for
every applicant, made from the application form answers, and a way to move to
the next applicant without going back to the list.

Decided along the way (2026-12-07):
- Option A: build it from the form answers. No AI, no outside service, always
  exactly what the applicant typed.
- No "Skills and languages" box: the form does not ask for them, and no new
  questions were added.
- The applicant page stays as it is; Candidate stays the first button.

## What changed

| Where | Change |
|---|---|
| Applicant page | A **"Standard CV ↗"** button at the end of the row (after History), and a **"Applicant 3 of 16 in your list · ◀ Previous · Next ▶"** bar above the name |
| New page `/hiring/applications/<reference>/cv` | The Standard CV: name, post, total experience, notice period; work experience (latest first); education (highest first); CTET, B.Ed., current and expected salary. **Print or save as PDF** button, Previous / Next |
| Applications list | Remembers its filters and order for the current browser tab, so Previous / Next walks exactly that list |

### Privacy, as on the applicant page

- The Standard CV uses the same data and the same rules per role as the
  applicant page. The Auditor sees no salary; Interviewers, people without an
  HR role and signed-out visitors cannot open it.
- **No city and no photo** on the Standard CV: the city is a personal detail
  (shown only after Reveal, which is recorded), and the photo is a document
  (each opening is recorded). Initials are shown instead.
- Previous / Next sends only positions and reference numbers, never names.
- Opening the Standard CV counts as opening the application (a New
  application moves to Under review, as on the applicant page).

## Long dashes

The long dashes seen on the dashboard came from the **fake test
applications** ("Paper II — Mathematics & Science", "TGT — Mathematics"). The
test data now uses a plain "-", and the 89 fake applications on this laptop
were cleaned. Applicants can still type a long dash themselves; their answers
are shown as typed.

## Screenshots

In `design/screenshots/standard-cv/` (fake data):

| File | Shows |
|---|---|
| `01-today-real-page.png` | The applicant page before this change |
| `02-with-new-button.png`, `03-standard-cv.png`, `04-phone.png` | The approved example (mockup) |
| `05-real-applicant-page.png` | The real applicant page with the new button and Previous / Next |
| `06-real-standard-cv.png` | The real Standard CV (HR Admin) |
| `07-real-standard-cv-auditor.png` | The real Standard CV as the Auditor sees it (no salary) |

## Tests

New: 45 checks in the applications suite (Standard CV page for every role,
Previous / Next matches the list order for 3 filter and sort combinations,
bad and unknown filters refused, only references sent, read-only) and 7 unit
checks for the new address. See the test results in the pull request.

## To check

1. **Previous / Next** appears only when the applicant was opened from the
   Applications list in the same browser tab. From an email link it is hidden.
2. **Print or save as PDF** uses the browser's own print window ("Save as PDF"
   there). The menu and buttons are left out of the printout.
3. Interviewers do not get the Standard CV yet; they keep their own candidate
   page. It can be added there later if wanted.
