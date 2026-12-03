# Phase 3, checkpoint 6: Emails, saved filters and duplicates

Date: 2026-12-03. Branch: `phase3-checkpoint6` (from main after PR #12).
Nothing in this checkpoint is committed yet. Local only, fake data only.
Nothing was deployed.

## Summary

| Goal | Result |
|---|---|
| "Application received" email when an application arrives | **Yes.** Sent by the dashboard, to the applicant only |
| "Shortlisted", "Not selected" and "Offer" emails | **Yes.** Only when HR leaves the tick box ticked (ticked by default) |
| "Not selected" waits 2 hours, and is stopped by an undo | **Yes** |
| Emails never give the rejection reason or personal details | **Yes.** Only the job, the reference number and what happens next |
| "Please do not reply" plus an HR contact address | **Yes.** The address is a setting (fake `hr@example.test` for now) |
| Sender name "Sequoia HR" | **Yes** |
| Same person, same post: kept once | **Yes.** The second one is not stored; the person is emailed their earlier reference |
| Re-applying after a rejection 6+ months ago | **Allowed** |
| "Also applied for" on the applicant page | **Yes** |
| Saved filters, personal, up to 20 | **Yes** |
| "Talent pool" filter on the list | **Yes** |
| Tests through the API | **Yes.** 73 new checks plus 8 new unit tests, all passing |

## The emails (draft wording)

Every email goes only to the applicant's own address, from **Sequoia HR**.
None of them contains the name, mobile, address, date of birth, salary,
documents or the rejection reason. Each one ends with:

> Please do not reply to this email. If you have a question, write to
> **hr@example.test** and quote your reference number. Please do not send
> personal documents by email.
> Sequoia HR

| Email | When | Subject | Text |
|---|---|---|---|
| Application received | As soon as the application reaches the dashboard | Application received: TGT (Math) (SQF-…) | Thank you for applying for the post of TGT (Math) at Sequoia. We have received your application. Your reference number is SQF-…. Please keep it, and quote it if you contact us. We will contact you by email if your application is shortlisted. |
| Shortlisted | HR presses Shortlist, box ticked | Your application has been shortlisted: … | Good news: your application for the post of … (reference …) has been shortlisted. We will email you the interview details soon. |
| Not selected | 2 hours after HR presses Reject, box ticked | Your application for … | Thank you for your interest in the post of … at Sequoia (reference …). After careful review, we will not be taking your application further at this time. *(If they agreed to the talent pool:)* As you agreed when you applied, we will keep your application on file for 12 months and may contact you about other suitable posts. We wish you every success. |
| Offer | HR presses Offer sent, box ticked | Offer for the post of … | We are pleased to let you know that we would like to offer you the post of … (reference …). A member of our HR team will contact you shortly with the details. |
| Already applied | Someone applies again for the same post | You have already applied for … (SQF-earlier) | We received another application from this email address for the post of …. You had already applied for this post. Your reference number is SQF-earlier. We keep one application per person for each post, so the new one has not been added. There is no need to apply again. |

The wording is in one place in the code (`hiring/notify.py`), so changing it
later is a small edit. A Settings screen to edit it is planned for a later
checkpoint.

## Who can do what (enforced by the server)

| | HR Admin | HR Manager | Interviewer | Auditor |
|---|---|---|---|---|
| Send stage emails (tick box on Shortlist, Reject, Offer sent) | Yes | Yes | No | No |
| Stop a held "Not selected" email (by undoing the rejection) | Yes | No | No | No |
| Save, use and delete **their own** filters | Yes | Yes | No (no Applications screen) | Yes |
| See or delete someone else's saved filters | No | No | No | No |
| See "Also applied for" | Yes | Yes | No | No (no contact section) |

## Screenshots

In `design/screenshots/cp6/`:

| File | Shows |
|---|---|
| `01-hr-admin-applications-saved-filters.png` | Applications with the "Saved filters…" menu, the new Talent pool filter (set to "agreed") and "Save this filter" |
| `02-hr-admin-save-filter-dialog.png` | Save dialog: name, what will be saved, your saved filters with Delete |
| `03-hr-admin-reject-dialog-email-box.png` | Reject: the "not selected" email box, ticked, with the 2-hour note |
| `04-hr-admin-shortlist-dialog-email-box.png` | Shortlist: the "shortlisted" email box, ticked |
| `05-hr-admin-applicant-also-applied-history.png` | Applicant page: "Also applied for", and history with "Email sent" and "Applied again" by System |
| `06-mailpit-application-received.png` | The "Application received" email |
| `07-mailpit-already-applied.png` | The "You have already applied" email, with the earlier reference |
| `08-mailpit-not-selected.png` | The "Not selected" email (with the talent pool line), sent after the wait |
| `09-mailpit-shortlisted.png` | The "Shortlisted" email |

The applicant "Demo Duplicate Applicant" and the emails are fake, made only
for these pictures.

## What was built

- **Emails** (`hiring/notify.py`, new): the five emails above, all through
  Frappe's normal email queue. Each one is written into the applicant's
  history ("Email sent: Shortlisted"), without the email address.
- **Tick boxes** on Shortlist, Reject, Offer sent and on "Reject after the
  interview", ticked by default. The server only sends when the box was
  ticked; a hidden or missing box means no email.
- **Held rejection email:** queued to go out 2 hours later. History shows
  "Email held: Not selected (sends at 15:06 unless undone)". Undoing the
  rejection removes it before it is sent and records "Email withdrawn".
- **Duplicates** (ingest): before storing, the dashboard looks for an earlier
  application with the same email address (any letter case) for the same
  post. If found:
  - the new one is not stored;
  - the website gets the reply "duplicate" with its own reference, so the
    WordPress plugin needs **no change** and stops retrying;
  - the person is emailed their earlier reference, once (a retry of the same
    submission does not send it again);
  - the first application's history gets "Applied again: New application on
    3 Dec 2026 for the same post (not kept)".
  - An earlier application rejected **6 or more months ago** does not block a
    new one.
  - Two applications for the same post arriving at the same instant are
    checked one after the other (the job row is locked), so both cannot slip
    through.
- **Also applied for:** the applicant page lists the same person's
  applications for other posts, with links and their stage.
- **Saved filters** (`Hiring Saved Filter`, new): a "Saved filters…" menu and
  a "Save this filter" button on Applications. Names up to 60 characters, no
  phone numbers; up to 20 per person; saving under an existing name replaces
  it; delete from the same dialog. Every filter is checked by the same rules
  as the list itself before it is saved.
- **Talent pool filter:** "Agreed to be kept on file" / "Not agreed".
- **History wording:** actions done by the website delivery account now show
  "System" instead of the account's address.
- **Sender:** the local email account is now named "Sequoia HR".
- **Setting:** `HIRING_CONTACT_EMAIL` in the local `.env` (fake
  `hr@example.test`).
- Version 0.3.6.

## Test results

All passing.

| Suite | Result |
|---|---|
| **New:** emails, duplicates, saved filters (`local-frappe/tests/test_hiring_emails.py`) | 73 passed |
| Stages and interviews | 177 passed |
| Documents, scan and record | 154 passed (see note) |
| HR screen sign-in and blocking | 178 passed |
| Applications list and applicant page | 134 passed |
| Dashboard unit tests (8 new) | 110 passed |
| Dashboard ingest test | 77 passed |
| Local dashboard checks | 52 passed |
| Form plugin tests | 38 passed |
| Local WordPress checks | 20 passed |
| Website → dashboard end-to-end | 54 passed |

Note: the documents test first failed once (153 of 154). The cause was the
fake interviews made for the checkpoint 5 screenshots: one was on the test's
own applicant, so the interview taker was rightly allowed to open its CV.
The test now clears interviews on its applicant before it starts, and passes.

Two problems were found and fixed while testing:
- Frappe only lets the Administrator delete a queued email, so "undo" could
  not withdraw the held rejection email. It now removes the waiting email
  directly, and only if it has not been sent.
- (Test only) the job title shown is the post's name on the site, e.g.
  "TGT (Math)".

### What the new test checks

`local-frappe/tests/test_hiring_emails.py` sends real signed applications to
the dashboard and signs in as each fake HR account:

- Sender name and the contact address setting.
- "Application received": one email, to the applicant only, correct
  subject, "please do not reply", contact address, no name, mobile, address
  or date of birth, no attachments, recorded in the history without the
  address.
- Duplicates: the reply is "duplicate" with the website's reference; nothing
  stored; one email with the **earlier** reference; one history note; a retry
  sends nothing more; a different post is accepted; rejected 1 month ago is
  still a duplicate; rejected 7 months ago is accepted; email letter case
  does not matter.
- Stage emails: none when the box is not ticked; the shortlist and offer
  emails when ticked; the rejection email is held for 2 hours, not sent
  early, withdrawn by an undo, and once the 2 hours pass it goes out without
  the reason; the Interviewer and Auditor cannot trigger emails.
- Saved filters: personal (another person can neither see nor delete them),
  defaults are not stored, same name replaces, 9 kinds of bad input refused,
  the limit of 20, POST and anti-forgery token required, the Interviewer
  refused.
- Talent pool filter matches the database; a bad value is refused.
- "Also applied for" and "System" in the history.

### How to run it

```bash
python3 local-frappe/tests/test_hiring_emails.py
```

## Assumptions and decisions to check

1. **Email wording** (table above) is my draft. Tell me any changes.
2. **Contact address** is the fake `hr@example.test`. The real one (a shared
   inbox such as hr@ or careers@, or HR's own address) is set in phase 4.
3. **Duplicate = same email address + same post.** A different email address
   from the same person is treated as a new person (we never compare names
   or mobiles).
4. **The duplicate is not kept at all**, not even its documents. If the
   person wanted to send a newer CV, HR has to ask them for it.
5. **"Rejected 6 months ago"** counts from the day of the rejection, not from
   the first application.
6. **Interview cancellations still email straight away**, even when the
   rejection email is held for 2 hours. So, if HR rejects someone with an
   interview booked, the candidate gets "interview cancelled" at once and
   "not selected" 2 hours later.
7. **Undo is the only way to stop the held email.** HR Manager cannot undo,
   so cannot stop it; only HR Admin can.
8. **Going back from On hold sends no email** (it is not a new shortlisting).
9. **Saved filters remember the search box too.** If someone saves a search
   for a name, that name is stored in their own saved filter (only they see
   it).
10. **Talent pool filter** uses the consent tick from the form; nothing
    removes people after 12 months yet (planned with data retention).
11. **No email is sent for "Joined", "On hold", "Under review" or "Selected".**
12. The WordPress plugin is unchanged.
13. **Replies:** if someone replies anyway, the reply goes to the sending
    address (`hiring@…`), which nobody reads. I can make replies go to the HR
    contact address instead. Your choice.
14. **Rejecting after an interview** uses the same tick box and 2-hour wait.
    It is checked by the same server code as the Reject button, but the new
    test only presses Reject on the applicant page.

## Try it

1. Sign in at http://127.0.0.1:8090/hiring as `hr.admin@example.test`.
2. Open **Applications**, pick filters, press **Save this filter**, then use
   the **Saved filters…** menu.
3. Open an applicant in Under review, press **Shortlist**, keep the box
   ticked, then open http://127.0.0.1:8025 to see the email.
4. Press **Reject**: the history shows "Email held". Undo it (HR Admin) and
   the history shows "Email withdrawn".
