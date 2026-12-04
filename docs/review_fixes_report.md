# Review fixes (5 bugs from the 2026-12-04 review)

Date: 2026-12-04. Branch: `review-fixes` (from main after PR #17).
Nothing is committed yet. Local only, fake data only. Nothing was deployed.
Dashboard version 0.3.11, form plugin version 0.5.1.

## Summary

| # | Problem found | Fixed |
|---|---|---|
| 1 | The form accepted some files the dashboard refuses (PDFs with scripts, fillable XFA forms or launch actions; cut-off photos and scans), so those applications never arrived | **Yes.** The form now checks files the same way and tells the applicant. If an application still cannot be delivered, HR gets an alert email (reference number only) |
| 2 | The form and the dashboard used different email rules and treated invisible spaces differently | **Yes.** Same email rule on both sides; invisible spaces are stripped. One shared list of tricky examples is tested on both sides |
| 3 | A delivery retried after a delay could be refused as "too old"; refusals for a wrong key counted towards giving up | **Yes.** Each attempt is signed at its own send time; a "not authorised" refusal never counts towards giving up |
| 4 | Rejecting cancelled interviews that had already happened and always emailed the candidate | **Yes.** Only upcoming interviews are cancelled. The candidate is told only if "send email" is ticked. Panel and candidate messages wait 2 hours (straight away if the interview is less than 2 hours away). Undo brings the interviews back |
| 5 | Moving to Selected left interviews open; On hold blocked interview decisions; reminders went out for candidates who had moved on | **Yes.** Selected closes past interviews as cleared and cancels upcoming ones. Interviews can still be decided while On hold. Reminders and Home counts skip candidates who have moved on |

## What HR sees

Screenshots are in `design/screenshots/review-fixes/`:

| File | Shows |
|---|---|
| `01-reject-cancels-upcoming-interviews.jpg` | Reject dialog: what happens to upcoming interviews, and the 2-hour wait |
| `02-select-closes-interviews.jpg` | Select dialog: the past interview closed as cleared, the upcoming one cancelled |
| `03-undo-restores-interviews.jpg` | Undo dialog: the cancelled interview comes back |

The applicant in the screenshots is fake. For the pictures, a fake interview
for tomorrow was added to it, then it was rejected and the rejection undone;
it is back at Interview with both interviews, and no email was sent.

The form's two new messages (no screenshot, because that would mean filling in
the whole form; the tests check the exact wording):
- "The file for *(field)* has fillable or interactive parts. Print it to PDF
  (or save it as a plain PDF) and upload that."
- "The file for *(field)* is damaged or incomplete. Upload it again, or take a
  new photo or scan."

## Test results

All passing, on the final build.

| Suite | Result |
|---|---|
| Stages and interviews (new: reject, select, undo, On hold, reminders) | 207 passed |
| HR screen sign-in and blocking | 181 passed |
| Documents, scan and record | 154 passed |
| Applications list and applicant page | 134 passed |
| Sign-in and audit log | 97 passed |
| Dashboard ingest test (new: shared email list) | 79 passed |
| Emails, duplicates and saved filters | 76 passed |
| Clearing out old applications | 68 passed |
| Website → dashboard end-to-end | 54 passed |
| Local dashboard / WordPress checks | 52 / 20 passed |
| Form plugin tests (new: files, emails, signing, alert) | 335 + 123 + 42 passed |
| Dashboard unit tests (new: shared lists checked against the dashboard) | 130 passed |

The shared tricky examples are in `wp-plugin/tests/tricky_inputs.json` and
`wp-plugin/tests/tricky_files/` (made by `make_tricky_files.py`). Both the
form and the dashboard tests read them, so the two sides cannot drift apart
again without a test failing.

## Assumptions and decisions to check

1. **The alert email goes to the WordPress admin address** unless
   `SQF_DELIVERY_ALERT_EMAIL` is set in `wp-config.php`. Phase 4: set it to an
   HR address.
2. **The 2-hour wait** applies to the panel's and the candidate's
   cancellation messages after a rejection. If the interview is less than 2
   hours away, they go at once.
3. **"Took place" means the start time has passed.** An interview that started
   10 minutes ago counts as taken place: it is kept on Reject, and closed as
   cleared on Select.
4. **Undo after the 2 hours**: the interview comes back and everyone already
   told gets a "going ahead" invitation.
5. **Moving to Selected tells the panel and candidate at once** about the
   cancelled upcoming interviews (no wait), since nothing is being undone.
6. **Still not fixed** (not approved yet): the 14 smaller items from the
   review, and moving back from On hold still drops the note.
7. **The sign-in lock-out is switched off on this laptop** again; it is on for
   the real system.
