# Phase 3, checkpoint 5: Stages and interviews

Date: 2026-12-03. Branch: `phase3-checkpoint5` (from main after PR #11).
Nothing in this checkpoint is committed yet. Local only, fake data only.
Nothing was deployed.

## Summary

| Goal | Result |
|---|---|
| Stage buttons on the applicant page | **Yes.** Only the moves allowed from the current stage are shown, and the server checks every move again |
| Reject needs a reason; "Other" needs details | **Yes** |
| On hold, and back to the earlier stage | **Yes** |
| Undo a rejection (HR Admin only, with a reason) | **Yes** |
| Two people pressing at the same moment | **Exactly one move happens**; the other is asked to refresh |
| HRMS's own status kept in step | **Yes** (Open / Hold / Rejected / Accepted) |
| Interviews screen as in the mockup | **Yes.** Upcoming, Waiting for feedback, Waiting for decision, Past |
| Schedule, change and cancel, with calendar invitations | **Yes.** One email per person, with a calendar file |
| Reminders 1 day and 1 hour before | **Yes.** Our own job; HRMS's reminders are off |
| Decisions: Select, Next round, Reject | **Yes** |
| Interviewer sees only their own candidates, for 30 days | **Yes.** The page shows the date their access ends |
| Feedback: 1-5 per skill, Recommend or not, comments, once | **Yes** |
| Fake mailbox (Mailpit) | **Yes.** At http://127.0.0.1:8025 |
| Tests through the API | **Yes.** 177 new checks, all passing |

## Who can do what (enforced by the server)

| | HR Admin (HR) | HR Manager (Boss, admin manager) | Interviewer | Auditor |
|---|---|---|---|---|
| Stage buttons | Yes | Yes | No | No |
| Undo a rejection | Yes | No | No | No |
| Schedule, change, cancel interviews | Yes | Yes | No | No |
| Select / Next round / Reject after an interview | Yes | Yes | No | No |
| Sit on an interview panel and give feedback | Yes | Yes | Yes | No |
| Candidate details | Everything | Everything | Own candidates only: qualifications (no Class X), experience, CV and certificates | As before (no salary, no personal details) |
| Read the panel's comments | Yes | Yes | Only their own | No (sees that interviews took place) |

## Screenshots

In `design/screenshots/cp5/`:

| File | Shows |
|---|---|
| `01-hr-admin-interviews-upcoming.png` | Interviews, Upcoming tab, with "Waiting for your decision" on top |
| `02-hr-admin-interviews-waiting-feedback.png` | Interviews whose time has passed, with how much feedback has arrived |
| `03-hr-manager-schedule-form.png` | Schedule form: candidate, round (only rounds for that job), type, date and time, interviewers, place, reminders, invitation |
| `04-hr-admin-applicant-stage-buttons.png` | Applicant in Under review: Shortlist, Reject, On hold |
| `05-hr-admin-reject-dialog.png` | Reject: reason required, details |
| `06-hr-manager-applicant-interviews.png` | Applicant in Interview: Select, Reject, On hold, Schedule interview; interviews with ratings and comments |
| `07-interviewer-my-interviews.png` | The interview taker's "My interviews" |
| `08-interviewer-candidate-feedback.png` | The interview taker's candidate page: limited details, access end date, feedback form |
| `09-auditor-applicant-interviews.png` | Auditor: interviews listed, no comments, no buttons |
| `10-interviewer-phone.png` | My interviews on a phone |
| `11-mailpit-candidate-invitation.png` | The candidate's invitation email in the fake mailbox |

The interviews in the screenshots are fake. They were added only for these
pictures and use the existing fake applicants.

## What was built

1. **Stage buttons** on the applicant page.
   - The allowed moves: New → Under review; Under review → Shortlisted;
     Interview → Selected; Selected → Offer sent; Offer sent → Joined.
     Reject and On hold are available from every open stage.
   - **Interview** is reached only by scheduling the first interview.
   - **Back** returns an On hold applicant to the stage they were in before.
   - **Undo rejection** (HR Admin only, reason required) returns the applicant
     to the stage they were in before.
   - Every move is recorded in the history: who, when, from, to, and the
     reason.
2. **Interviews screen** (`/hiring/interviews`).
   - **Upcoming**: grouped by day, with Change and Cancel.
   - **Waiting for feedback**: the time has passed and not everyone has sent
     feedback. HR can still decide here.
   - **Waiting for decision**: everyone on the panel has sent feedback. The
     panel's ratings and comments are shown next to Select, Next round and
     Reject.
   - **Past**: decided or cancelled, last 90 days.
3. **Scheduling.**
   - Only Shortlisted candidates, or candidates already in Interview, can be
     scheduled.
   - The round list depends on the job category:
     - teaching: Demo class, Panel
     - sports: Skill trial, Panel
     - technology: Technical, Panel
     - operations: Panel
   - Up to 6 interviewers, chosen from HR Admin, HR Manager and Interviewer
     accounts.
   - The date can't be in the past or more than a year ahead, and the end time
     must be after the start.
   - The same round can't be booked twice for one candidate.
4. **Emails and calendar files.**
   - Each person gets their own email, so nobody sees anyone else's address.
   - Each email contains only the reference, job role, round, date, time,
     type and place.
   - The calendar file adds the interview to Outlook, Google Calendar or
     Apple Calendar. A change updates that same entry, and a cancellation
     removes it.
   - Interviewers also get a link to the candidate page. The candidate does
     not.
   - When an interviewer is removed from a panel, their calendar entry is
     removed too.
   - "Sent via ERPNext" is no longer added at the bottom of emails.
5. **Reminders.**
   - A job checks every 5 minutes and sends the 1-day and 1-hour reminders
     that were ticked, each one only once.
   - Changing an interview's time resets its reminders.
   - HRMS's own reminder emails are switched off: they would put the
     applicant's internal ID and every address in one email.
6. **Interviewer page** (`/hiring/interviews/<reference>`).
   - It shows:
     - the candidate's name, job and experience
     - qualifications without Class X
     - the experience table
     - the CV and certificates, to open and read
   - It never shows:
     - email or phone
     - salary
     - photo or signature
     - notes or history
     - the application record
   - Any other candidate gives "not found", so an interviewer can't tell who
     else applied.
   - It shows "Your access to this candidate ends on <date>": 30 days after
     their last interview with that candidate. After that the page, the
     documents and the list entry disappear.
   - Each time an interviewer opens a document, it is recorded in the
     applicant's history.
7. **Feedback.**
   - A 1–5 rating for each of the round's 3 skills, Recommend or Do not
     recommend, and comments (no phone numbers).
   - It can be sent from the interview day onward, once only, and only by
     people on that interview's panel.
   - It is stored in HRMS's own Interview Feedback.
8. **Decisions.**
   - **Select** closes the interview as Cleared and moves the candidate to
     Selected.
   - **Next round** closes it as Cleared and opens the schedule form for the
     same candidate.
   - **Reject** closes it as Not cleared and rejects the candidate. The
     reason defaults to "Did not clear the interview".
   - Rejecting a candidate from the applicant page cancels their upcoming
     interviews, and everyone invited gets the calendar cancellation.
9. **Mailpit (the fake mailbox).**
   - It runs in its own container, pinned by digest, and is read-only.
   - Its inbox opens at http://127.0.0.1:8025 on this Mac only.
   - The site sends every email there, so nothing leaves the machine.

## Test results

All passing.

| Suite | Result |
|---|---|
| **New:** stages and interviews (`local-frappe/tests/test_hiring_interviews.py`) | 177 passed |
| Documents, scan and record | 154 passed |
| HR screen sign-in and blocking | 178 passed |
| Applications list and applicant page | 134 passed |
| Dashboard unit tests (12 new) | 102 passed |
| Dashboard ingest test | 77 passed |
| Local dashboard checks (7 new Mailpit checks) | 52 passed |
| Form plugin tests | 38 passed |
| Local WordPress checks | 20 passed |
| Website → dashboard end-to-end | 54 passed |

### What the new test checks

- **Stage buttons:**
  - The Interviewer, the Auditor, a user with no HR role and signed-out
    visitors can't move anyone.
  - A plain link (GET) and a wrong anti-forgery token are refused.
  - Every move that skips a stage, or reaches Interview by a button, is
    refused.
  - A screen that is out of date is refused.
  - Rejecting checks the reason, the details and phone-like text.
  - Undo is HR Admin only.
  - HRMS's own status is checked after every move.
  - Two moves at the same moment: exactly one succeeds and is recorded.
- **Scheduling:**
  - Every form check listed above is tested.
  - Candidates who aren't shortlisted are refused.
  - The interview is saved in HRMS's own Interview, and the first one moves
    the candidate to Interview.
  - The history records it.
- **Emails, read back from Mailpit:**
  - One email per person, with no Cc or Bcc and a calendar file.
  - The applicant's name never appears, and no other person's address
    appears.
  - The calendar file uses the correct UTC time (10:00 India time = 04:30Z).
  - Changes keep the same calendar entry with a higher number, and
    cancellations remove it.
  - Reminders are sent once each.
- **Interviewer:**
  - Sees only their own candidates, with no email, salary, phone, Class X,
    notes, photo, signature or record.
  - Can open the CV and certificates only, and each opening is recorded.
  - Loses access after 30 days; it is still there at 29 days.
- **Feedback:**
  - Refused for people not on the panel, before the interview day, a second
    time, and after the decision.
  - Refused with a missing or wrong rating or phone numbers in the comments.
  - Ratings are stored the way HRMS expects.
- **Decisions:**
  - Roles are checked.
  - Select, Next round and Reject each have the right effect.
  - Nothing is saved when Reject's reason is incomplete.
  - Cancelled or already decided interviews can't be decided.

### How to run it

```sh
python3 local-frappe/tests/test_hiring_interviews.py
```

## Assumptions and decisions to check

1. **The admin manager can Select and Reject**, as agreed for now ("keep them
   for now"). The admin manager and the Boss both have the HR Manager role.
2. **Rejecting a candidate cancels their upcoming interviews automatically.**
   Everyone invited, the candidate included, gets the cancellation email.
   No "not selected" email is sent yet (checkpoint 6).
3. **HR can decide before every interviewer has sent feedback** (from the
   "Waiting for feedback" tab), for example when an interviewer forgets.
4. **Next round keeps the candidate in Interview.** The schedule form opens,
   but if HR closes it, the candidate stays in Interview with no interview
   booked.
5. **The same round can't be booked twice** for one candidate, unless the
   earlier one was cancelled or not cleared. To repeat a round, cancel the
   earlier one first.
6. **The round of a booked interview can't be changed.** Cancel it and
   schedule a new one.
7. **HR Admin and HR Manager can open the panel page** for any candidate. It
   shows only interviews where they were on the panel.
8. **The 30 days count from the date of the interviewer's last interview**
   with that candidate, cancelled ones excluded. Their feedback stays with
   HR after that.
9. **Times are India time.** The calendar file converts them, so they show
   correctly in any calendar.
10. **Emails can't be withdrawn.** If an invitation goes out and the
    interview is then changed or cancelled, an update or cancellation
    follows automatically.
11. **Reminders can be up to 5 minutes late** (the job runs every 5 minutes).
    A "1 day before" reminder for an interview booked less than a day ahead
    is sent at the next run.
12. **Candidates get no sign-in link and cannot reply with documents** (the
    email says so). Replies would go to the sender address, which is not
    read yet.
13. **The real email provider comes later** (Brevo, Amazon SES or your
    Outlook account). Until then every email goes to the fake mailbox.
14. **Mailpit's inbox network** allows the inbox page to be opened on this
    Mac. Mailpit itself is told not to fetch anything from the internet.
15. **Interviewers see a document that failed the virus scan** in the list
    (for example "Held by virus scan"), but cannot open it, the same as HR.
16. **The four rounds and their skills** come from the earlier decision.
    Changing them, for example "Teaching" to "Teaching / demo class", is
    a one-line change.
17. **HRMS stores ratings as fractions** (4 stars = 0.8). Our screens show
    them out of 5.
18. **App version is now 0.3.5**, so browsers load the new screens.
19. **The demo interviews stay in the local database** for you to look at.
    They are fake.
20. **Not in this checkpoint**, as agreed:
    - the "send standard email" tick box on Shortlist and Reject
      (checkpoint 6)
    - real email sending
    - Settings for rounds and the HR team

## Try it

- HR screen: http://127.0.0.1:8090/hiring/interviews
- Fake mailbox: http://127.0.0.1:8025
- Test accounts: as before. The password is in `local-frappe/.env`.
