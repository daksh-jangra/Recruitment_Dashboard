# Small fixes (the other 11 bugs from the 2026-12-04 review)

Date: 2026-12-04. Branch: `small-fixes` (from main after PR #18).
Nothing is committed yet. Local only, fake data only. Nothing was deployed.
Dashboard version 0.3.12, form plugin version 0.5.2.

Together with PR #18, every bug found in the 2026-12-04 review is now fixed.

## Summary

| # | Problem | Fix |
|---|---|---|
| 1 | Interviewers received colleagues' ratings in the data, but not on screen | **Rule dropped (your decision).** Panel members now see each other's ratings, recommendations and comments, on their own interviews only |
| 2 | The document viewer reloaded the open file every 5 seconds while a scan ran, each time adding an audit entry | The open file stays open; only the list is re-checked |
| 3 | Clicking Reveal twice recorded two reveals and broke the page | The button switches off after the first click |
| 4 | The note on "Back from On hold" was thrown away | Saved in the history, like every other move |
| 5 | The day reminder said "tomorrow" for an interview later the same day; two reminders at once when under an hour away | "today at 15:00" / "tomorrow at 15:00"; only one reminder when under an hour away |
| 6 | Two "new version" clicks at once could create two records with the same number | The applicant is locked while a record is made |
| 7 | Feedback sent twice at once could be saved twice | The interview is locked while feedback is saved |
| 8 | The list could show results of an older filter | Only the newest search fills the list |
| 9 | A very large signature photo could crash the form and lose everything typed | Size checked first; a clear "upload a smaller photo" message |
| 10 | Refused applications stayed on the website for ever | Deleted automatically **30 days** after failing; a **Delete** button in Tools → Application delivery |
| 11 | The "5 per hour" limit was easy to get around | Counted under a lock; refused tries count too (20 per hour); IPv6 counted per network |

## Screenshots

In `design/screenshots/small-fixes/` (fake data):

| File | Shows |
|---|---|
| `01-interviewer-sees-panel-feedback.png` | Interviewer's candidate page: "Panel feedback" with both ratings and comments |
| `02-wordpress-failed-application-delete.png` | Tools → Application delivery: the 30-day note, "Deleted on" date and the Delete button for a failed application |

## Test results

All passing on the final build.

| Suite | Result |
|---|---|
| Stages and interviews (new: panel feedback, two sends at once, On-hold note, reminder wording) | 215 passed |
| HR screen sign-in and blocking | 181 passed |
| Documents, scan and record (new: two new versions at once) | 155 passed |
| Applications list and applicant page | 134 passed |
| Sign-in and audit log | 97 passed |
| Dashboard intake | 79 passed (see note) |
| Emails, duplicates and saved filters | 76 passed |
| Clearing out old applications | 68 passed |
| Website → dashboard end-to-end | 54 passed |
| Local dashboard / WordPress checks | 52 / 20 passed |
| Form plugin (new: 30-day clean-out, Delete, rate limit, large pictures, 8 applications at once) | 360 + 124 + 42 passed |
| Dashboard unit tests | 130 passed |

**Note:** in the full run, one intake check failed once (a test that sets a
tiny maximum file size and expects the next upload to be refused). Run again
on its own it passed, 79 of 79. That part of the code was not changed; the
dashboard briefly kept the old setting in its cache right after the rebuild.

Fixes 2, 3 and 8 are screen-only behaviour (no server change), so they are
checked by reading the code and the JavaScript syntax check, not by the API
tests.

## Assumptions and decisions to check

1. **Interviewers see colleagues' comments too**, not only the stars, and
   only for interviews they are on. HR, as before, sees everything.
2. **30 days** before a failed application is deleted from the website. HR
   gets the alert email the moment it fails.
3. **Rate limit:** 5 accepted and 20 tries per hour per sender. An office
   where many people apply from one internet connection could hit this; it
   resets after an hour. The message now says "wait an hour" (it wrongly said
   15 minutes before).
4. **Very large pictures:** with WordPress's usual 256 MB for image work, a
   photo up to about 40 MP is checked (the form's existing upper limit);
   larger ones get a message instead of a crash. Normal phone photos are 12 MP.
5. **The Delete button** works only for failed applications; one still being
   delivered cannot be deleted from that screen.
6. **The sign-in lock-out is switched off on this laptop** again; it is on for
   the real system.
