# Phase 2, checkpoint 4: the form and the dashboard working together

Date: 2026-12-02. Branch: `phase2-checkpoint4` (from `main`). Nothing
committed yet. Local only, fake data only. Nothing was deployed.

## Summary

The local website and the local HR dashboard are now connected. A new test
(`e2e/test_wp_to_dashboard.py`) fills in the **real form** like an applicant
would and follows each application all the way into the dashboard.

**It meets all three goals of this checkpoint:**

| Goal | Result |
|---|---|
| An application submitted on the local website appears in the dashboard with the same `SQF-…` reference | **Yes.** Same reference, same applicant, all 5 files identical byte for byte, all private |
| A retry creates no duplicate | **Yes.** Tested two ways: the applicant submitting the same form again, and the dashboard's reply getting lost |
| Dashboard downtime: nothing lost, nothing duplicated | **Yes.** The form keeps accepting applications, WordPress keeps them and tries again later, and each one arrives exactly once when the dashboard is back |

**But the first run failed, and that was useful.** It found four real problems
that the earlier tests could not see, because they never used the real form
and the real dashboard together. All four are fixed and tested.

## What the end-to-end test found and what was fixed

1. **The dashboard refused every real application (400).**
   - When an applicant *draws* their signature, the form stores it with no
     file name (there was no uploaded file). The dashboard insisted on a name.
     My Python copy of the form's format always had one, so the earlier
     tests passed.
   - **Fix (dashboard):** a drawn signature must have no name; uploaded files
     must have one.
   - A new check compares the rule with the plugin's code, so the two sides
     cannot drift apart again.
2. **Incomplete PDFs were thanked on the website, then refused by the
   dashboard (415).**
   - The form only checked that a PDF *starts* correctly. The dashboard needs
     a complete PDF to scan it for hidden scripts.
   - A cut-off upload would have shown the applicant "thank you" and then
     waited as "failed" for an administrator.
   - **Fix (form):** a PDF must end with the `startxref` marker that every
     complete PDF has. Otherwise the applicant sees the existing message:
     "The file for … is empty or could not be read. Upload it again."
   - The plugin's fake test PDFs were also incomplete. They are now proper,
     complete PDFs.
3. **Resubmitting the same form after delivery gave a new reference
   number.**
   - The form's token stays valid for 24 hours. After delivery, WordPress
     deleted its copy, so a second press of Submit (Back button, double click)
     looked like a new application.
   - The applicant was shown a **different** `SQF-…` number. The dashboard
     correctly refused the copy (409), so there was no duplicate, but
     administrators got a false "failed" warning.
   - **Fix (plugin):** after confirmed delivery, WordPress keeps a small
     receipt for 2 days, then deletes it. The receipt holds only the IDs, the
     reference, the job title and times, with no personal data. A resubmission
     now shows the original reference, and nothing is sent again.
4. **Retries could come too soon after a slow attempt.**
   - When the dashboard's app server was stopped, a request hung for the full
     60-second timeout. The retry wait was counted from the *start* of the
     attempt, so the next try was due almost at once.
   - **Fix (plugin):** the wait is now counted from when the attempt
     *ended*.

One flaky test was also fixed. The older dashboard test that deliberately
breaks a setting sometimes didn't see the new setting: it cleared the
dashboard's cache before saving. It now saves first, and it passed twice in a
row afterwards.

## Test results (all passing)

| Test suite | Result |
|---|---|
| **New:** form → dashboard end-to-end (`e2e/test_wp_to_dashboard.py`) | 54 passed, 0 failed (run twice) |
| Dashboard unit tests | 58 passed, 0 failed |
| Dashboard end-to-end on the local Frappe site | 77 passed, 0 failed (run twice after the fix) |
| Dashboard environment checks (`local-frappe/verify.sh`) | 41 passed, 0 failed |
| Plugin unit tests | 276 passed, 0 failed |
| Plugin HTTP tests | 110 passed, 0 failed |
| Plugin delivery tests (fake dashboard) | 38 passed, 0 failed (1 check applies only to an unconnected site) |
| WordPress container log contains no applicant data | Passed |
| WordPress environment checks (`local-wp/verify.sh`) | 20 passed, 0 failed |

### What the new end-to-end test does

1. **Normal delivery.** It submits the real form and checks:
   - the confirmation page's reference equals the stored one;
   - the application waits in the outbox, then a delivery run sends it;
   - the local copy is gone;
   - the dashboard has exactly one record, named by that reference, with the
     same email and job;
   - all files are byte-for-byte identical (SHA-256) and private;
   - the WordPress log says `delivered … code=created`.
2. **Same form submitted again after delivery.** It checks the applicant sees
   the same reference, nothing new is queued, the dashboard still has one
   record, and there is no false "failed" warning.
3. **Lost reply.** The test delivers an application, then puts the local
   copy back, as if the dashboard's "received" reply had never arrived. The
   next run is answered "duplicate", the copy is removed, and the dashboard
   still has exactly one record.
4. **Downtime.**
   - The dashboard's app server is stopped; two applications are submitted.
   - Then the whole dashboard is made unreachable; one more is submitted.
   - The test checks:
     - the form still thanks the applicants;
     - each application is kept with a retry error (502 or no connection);
     - an immediate second run does not try again;
     - nothing reaches the dashboard.
   - The dashboard is started again. After the real retry wait (about a
     minute, no shortcuts), all three arrive exactly once with the right
     references and files.
5. **Totals and logs.**
   - Exactly 5 applications from this run are in the dashboard.
   - The outbox is empty.
   - No applicant data appears in the WordPress log or in the dashboard
     containers' logs.

### How to run it

From the project folder, with both local stacks running:

```sh
local-wp/connect-dashboard.sh
```

```sh
python3 e2e/test_wp_to_dashboard.py
```

It takes about 3 minutes. It empties the local WordPress outbox and resets
the form's rate limit first. It briefly stops parts of the local dashboard and
always starts them again. The other test commands are unchanged (see
`docs/phase2_checkpoint3_report.md`).

## Assumptions and decisions to check

1. **Closed Job Openings: still your decision** (from checkpoint 3). An
   application for a post closed in the meantime is kept as "failed" until HR
   reopens the post and presses Resend.
2. **Receipt period: 2 days.**
   - The form token lasts 24 hours, so 2 days covers every possible
     resubmission with a day to spare.
   - After that, the receipt is deleted. A receipt holds no personal data, but
     it does keep a scrambled fingerprint of the applicant (as the outbox
     already did).
3. **The PDF completeness check** looks for `startxref` in the last 1,024
   bytes, which is where PDF readers look.
   - A rare PDF with extra data appended after its end would now be refused,
     with a request to upload it again.
   - Worth checking with sample PDFs from the tools applicants actually use
     (phone scanner apps, Word "Save as PDF"). Their files are complete PDFs,
     so I expect them to pass.
4. **Other PDFs the dashboard cannot read** (badly damaged in other ways) can
   still be accepted by the form and then refused by the dashboard. They are
   kept as "failed" with a warning to administrators; nothing is lost.
5. **The rate limit of 5 applications per hour per IP address.** All test
   applications come from one address, so the test resets the counter. On the
   live site, a shared office or school network could reach this limit. That
   was already a decision from phase 1; flagging it again because it matters
   more once real applicants use the form.
6. **A hanging dashboard holds each request for up to 60 seconds.** With many
   applications waiting, one delivery run could take several minutes. Runs are
   limited to 20 applications, and a lock stops two runs from sending the same
   application.
7. **Local connection only.** WordPress talks to the dashboard over plain
   `http://` on a private Docker network, with a local-only switch. A real
   server must use `https://`. This is not a deployment step yet.

## Phase 2 status

All four checkpoints of phase 2 are now done (this one awaits your review).
Nothing has been deployed, and nothing will be until all four phases are
complete.
