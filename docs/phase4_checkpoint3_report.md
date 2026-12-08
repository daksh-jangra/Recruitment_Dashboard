# Phase 4, checkpoint 3: HR acceptance testing

Date: 8 December 2026. Local copy only (fake data, no server contacted).

## What was done

1. Wrote the HR checklist: [hr_uat_checklist.md](hr_uat_checklist.md). Plain
   steps, "Do this / You should see / Pass or Fail", for every role, screen,
   stage change, interview, document, Standard CV and email.
2. Made four fake test accounts, one per role (`uat.admin`, `uat.manager`,
   `uat.interviewer`, `uat.auditor`, all `@example.test`). Their passwords
   are only in `local-frappe/uat-accounts.env`, which git ignores.
3. Sent four fake applications through the real website form (two jobs for
   one person, one sports job, one technology job, plus one repeat).
4. Walked through the whole checklist on the HR screen, each role in its own
   browser tab, and checked every email in the test inbox.

## Results

| Section | Steps | Result |
|---|---|---|
| A. Signing in | A1 to A6 | A1, A2, A3, A5 pass by hand. A4 and A6 (wrong or old code) not done by hand; covered by the sign-in test suite (99 checks). |
| B. An application arrives | B1 to B5 | All pass |
| C. Home | C1 to C4 | All pass (C2 wording corrected: the job name is the link) |
| D. Applications list | D1 to D6 | All pass (see problem 1) |
| E. Applicant page | E1 to E9 | All pass (the print window itself cannot open in the test browser) |
| F. Main path to Joined | F1 to F11 | All pass, see problems 2 to 5 |
| G. Other paths | G1 to G7 | All pass, see problem 5 |
| H. Role limits | H1 to H7 | All pass, see problem 6 |
| I. Audit log | I1 to I3 | All pass |
| J. Settings | J1 to J3 | All pass |

**No step failed.** Nothing was found that lets someone see or do more than
their role allows, and no email carried personal details.

Things that worked well and are worth telling HR:

- A repeat application is caught: no second record, the applicant gets an
  "already applied" email with the first reference, and the first record's
  History says so.
- Opening a New application moves it to Under review by itself.
- The "not selected" email waits 2 hours; undoing the rejection in that time
  removes it, and the audit log shows "Email withdrawn".
- The Interviewer sees only what they need and is told when their access ends.
- Every reveal, document view, stage move, interview and deletion shows up in
  the audit log by reference number, with the person and time.

## Problems found

None of these blocked HR from working. Status after the fixes of 8 December
(dashboard app 0.3.16, form plugin 0.5.6):

| # | Problem | Where | Status |
|---|---|---|---|
| 1 | The list said "1 applications". | Applications list, audit log | Fixed: "1 application", "1 entry" |
| 2 | The schedule form suggested a start time that had already passed, so the first try on the same day was refused. | Schedule interview | Fixed: for today it now suggests the next half hour at least 15 minutes away (at 11:46 it suggests 12:30 to 13:15) |
| 3 | HR could decide (Select, Next round, Reject) and panel members could send feedback before the interview's start time, as long as it was the interview day. The rule checked the day, not the time. | Interviews | Fixed (your choice, 8 December): feedback and decisions only from the start time; before that the form says when it opens |
| 4 | Average scores were cut, not rounded: ratings 4, 3, 4 (3.67) showed as 3.6. | Interview feedback | Fixed: scores are worked out from the exact ratings and rounded (3.7) |
| 5 | After **Next round**, the form picked the round just finished (Technical) instead of the next one (Panel). | Interviews | Fixed: it now picks the next round |
| 6 | The refusal pages offered a "Login" link to someone already signed in, and the back-office refusal showed the generic ERPNext page. | Refused pages | Fixed: a short "Not available" page with a link back to the person's own HR screen (still a refusal, HTTP 403) |
| 7 | The code page did not say which email the code went to. | Sign-in | Fixed: "Sent to (email). The code works for 5 minutes." |
| 8 | The thank-you page said HR would contact the applicant "using the email address or mobile number"; the email says "by email". | Website form | Fixed: the thank-you page now says "by email" |
| 9 | The plain-text version of every applicant email had a double space around the HR contact address. | Emails | Fixed: the address is now plain text, one space |
| 10 | (My mistake) The delete-on-request window already shows the reference, job, stage and date applied before deleting. | Settings | Nothing to fix |
| 11 | The revealed mobile number showed as `+919000000101`. | Applicant page | Fixed: `+91 90000 00101` |

Checked after the fixes: all automated suites pass (unit 132, access 182,
applications 179, documents 155, interviews 221 (5 new checks for problem 3), emails 76, sign-in and
audit 99, clean-out 68, ingest 80, form plugin 360 + 129 + 42). Fixes 1, 2,
4, 6, 7, 9 and 11 were also seen on screen. Fix 5 was checked on the
schedule form (Neha Sample's rounds are Technical then Panel) but not by
clicking Next round, because no fake interview was waiting for a decision.
Fix 8 was not seen on screen (it shows only after sending an application).
Fix 3 is covered by the tests only; no fake interview was set for later today.

## Not checked by hand (covered by the automated tests)

- A wrong or expired sign-in code (A4, A6), and the lock-out after 5 wrong
  tries (switched off on this local copy).
- The "not selected" email actually going out after 2 hours; only "held" and
  "withdrawn" were seen.
- Reminder emails 1 day and 1 hour before an interview.
- The Interviewer's access ending after 30 days.
- The nightly clean-out deleting old applications.
- The print window of the Standard CV (the test browser cannot open it).

## For the staging check (checkpoint 6)

- The "Open in Sequoia HR" link in the panel's invitation email uses the
  site's address setting. Locally it reads `http://localhost/hiring/...`
  (no port), so it does not open. On staging and production it must show
  the real HR screen address. Check one invitation email there.
- Run this same checklist on staging with HR clicking, and use it as their
  sign-off before go-live.

## Assumptions to verify

1. The four roles still match how Sequoia will work: HR = HR Admin, the Boss
   and the admin manager = HR Manager, the interview taker = Interviewer, and
   no one uses Auditor yet.
2. HR is happy with the email wording seen today (application received,
   already applied, shortlisted, interview invitation and cancellation,
   offer, not selected). The privacy note on the form still says DRAFT.
3. Feedback and decisions now wait for the start time (problem 3). If an
   interview really starts early, HR changes its time first.
4. HR will run this checklist on staging themselves (checkpoint 6), with
   fake data only.
5. The fake UAT accounts stay on the local copy only; they are never created
   on staging or production.
