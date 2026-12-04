# The Boss's form changes (after the 2026-12-03 demo)

Date: 2026-12-04. Branch: `form-changes-boss` (from main). Nothing is committed
yet. Local only, fake data only. Nothing was deployed.

## Summary

| Change | Result |
|---|---|
| 1. The form shows 2 job rows; "Add more jobs (up to 10)" opens jobs 3-10 | **Done** |
| 2. A proof upload under each job, required if the job is filled in | **Done.** Any proof: experience or relieving letter, offer or appointment letter, salary slip, employee ID card. Freshers need none |
| 3. A "Mark sheet / certificate" upload under each qualification, required if it is filled in | **Done.** Class X, XII, Graduation, PG, B.Ed., CTET and extra qualifications |
| 4. "Additional qualification 1" is no longer always shown | **Done.** All extras are behind "Add more qualifications (up to 5)" |
| The old Documents-section boxes (mark sheets, degrees, B.Ed./CTET, experience letters) | **Removed.** The Documents section now has only CV and photograph |
| Total upload limit | **40 MB** (was 20 MB). Each file is still up to 5 MB |
| The HR screen shows each proof | **Yes**, for example "Proof of job 1 (Sample Public School)" |
| Older applications | **Keep their files** and still arrive correctly |
| 5. Applications list: one "Teaching qualifications" filter (Any, CTET, B.Ed., Both) instead of separate CTET and B.Ed. filters | **Done.** No overlap: CTET = CTET only, B.Ed. = B.Ed. only, Both = both |
| Bug fix: Qualifications and Experience showed every row twice after Reveal, a note or a stage change | **Fixed** (display only; the data was never stored twice) |

## How the form behaves

- Each upload says what it needs. For jobs: "One file: experience or relieving
  letter, offer or appointment letter, salary slip, or employee ID card... You
  may cover your bank account number."
- If a filled-in job or qualification has no file, the error appears right
  under that box, for example "Upload the mark sheet or certificate for
  Class X."
- A file under an empty box is ignored and not sent.
- For sports and other non-teaching posts, B.Ed. and CTET are hidden, and any
  files there are ignored.
- The dashboard checks again on its side: a new application must have exactly
  one proof per filled job and qualification, or it is refused.

## Screenshots

In `design/screenshots/boss-form/`:

| File | Shows |
|---|---|
| `01-form-as-opened.png` | The whole form as an applicant first sees it |
| `02-form-add-more-opened.png` | The same, with "Add more jobs" and "Add more qualifications" opened |
| `03-form-phone.png` | The form on a phone-sized screen |
| `04-qualifications-each-with-its-upload.png` | Qualification boxes, each with its own upload |
| `05-two-jobs-each-with-its-proof.png` | The 2 job rows, each with "Proof of this job" |
| `06-applicant-page-with-proofs.png` | HR screen: an application with all its proofs |
| `07-applicant-after-reveal-no-doubles.png` | The same after pressing Reveal: rows are no longer doubled |
| `08-teaching-qualifications-filter-both.png` | Applications list filtered to "Both" (77 fake applications) |
| `09-teaching-qualifications-filter-ctet-only.png` | The same filtered to "CTET" only (5) |

The fake test files are tiny and some are copies of each other, so a few
documents show "same file as CV / résumé". Real applicants' files will differ.

## Test results

All passing, on the final build.

| Suite | Result |
|---|---|
| Form plugin tests (new checks for every proof rule) | 290 passed |
| Form sending and pages | 123 passed |
| Delivery to the dashboard | 38 passed |
| Local WordPress checks | 20 passed |
| Dashboard unit tests (7 new) | 122 passed |
| Dashboard ingest test (now 40 MB accepted, over 45 MB refused) | 77 passed |
| HR screen sign-in and blocking | 178 passed |
| Applications list and applicant page | 134 passed |
| Documents, scan and record | 154 passed |
| Stages and interviews | 177 passed |
| Emails, duplicates and saved filters (3 new checks) | 76 passed (one earlier run had 1 timing failure in an unrelated email check; two reruns were clean) |
| Sign-in and audit log | 97 passed |
| Website → dashboard end-to-end | 54 passed |
| Local dashboard checks | 52 passed |

The doubled-rows fix was checked in a real browser: 5 qualification rows and
2 job rows before Reveal, and the same after.

## Assumptions and decisions to check

1. **The live website's upload limits must be raised in phase 4.** The form now
   sends up to about 45 MB in one go. The web hosting's PHP settings (post size
   45 MB, 30 files) and the dashboard's web server (46 MB) must match. Locally
   they are already set.
2. **Frappe's own request limit was raised to 45 MB.** Frappe refuses anything
   over 25 MB by default, so a full application would have been refused. Files
   HR uploads through Frappe's own screens stay limited to 25 MB each.
3. **If the form shows an error, the applicant has to choose all files again.**
   This was already true for the CV and photo; browsers don't keep chosen files
   when a page reloads.
4. **One file per box.** Several pages should be combined into one PDF or one
   clear photo; the hint says so.
5. **Proof labels on the HR screen use what the applicant typed** for the
   organisation or qualification name, for example "Proof of job 1 (Sample
   Public School)".
6. **Interviewers see** the qualification proofs except Class X, and none of the
   job proofs (as with the old experience letters).
7. **Filters saved before change 5** are converted when they are read: CTET
   Yes + B.Ed. Yes becomes "Both", CTET Yes + B.Ed. No becomes "CTET", and so
   on. A saved "CTET: Yes" alone (which ignored B.Ed.) has no exact match in the
   new choices, so its teaching part is dropped. Only fake local filters exist,
   so nobody real is affected.
8. **There is no "Neither" choice** (people with no CTET and no B.Ed.). It can be
   added if HR wants it.
9. **Version numbers:** dashboard 0.3.8, form plugin 0.5.0.

## Try it

1. Form: http://localhost:8080/?page_id=5
2. HR screen: http://127.0.0.1:8090/login as `hr.admin@example.test`, with the
   code from http://127.0.0.1:8025. Open the newest application.
