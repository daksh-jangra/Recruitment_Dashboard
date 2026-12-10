# 9. Rollback: going back to the old forms

How to undo the switch-over if something goes wrong, so applicants can
apply again through the old forms while the problem is fixed.

**The old forms (2026-12-01)**

- Academic posts: a Google Form (external link on each post).
- All other posts: a Contact Form 7 form embedded in each post.

At the switch-over (checkpoint 7) each Careers "Apply Now" button is pointed
to the new form, and the old forms are retired. **Their existing submissions
are kept untouched.** Because nothing old is deleted, going back is quick.

**Who decides:** the Boss or the admin manager. Tell HR before and after.

---

## Part A. Before the switch-over: get ready to go back

Do these once, on the day of the switch-over, **before** changing anything.

### A1. Write down every old link and form

Make a private list (a spreadsheet kept by the Boss and the admin manager,
not in git) with, for each Careers post: the post's title, its page, and
what its "Apply Now" button pointed to (the Google Form link) or which
Contact Form 7 form it embedded (its shortcode, for example
`[contact-form-7 id="..."]`).

**Check it worked:** every post on https://seqfast.com/?page_id=55452 has a
row.

### A2. Note the page versions

WordPress keeps old versions of each page ("Revisions"). In wp-admin, open
the Careers page and each post you will change, and note today's latest
revision date and time in the list from A1.

**Check it worked:** each row in the list has a revision date.

### A3. Keep the old forms switched off, not deleted

- Google Form: in the form's **Responses** tab, turn off **Accepting
  responses**. Do not delete the form or its responses.
- Contact Form 7: leave the plugin installed and the forms in place (**Contact
  > Contact Forms**). Only the posts stop showing them.

**Check it worked:** the Google Form shows "no longer accepting responses";
**Contact > Contact Forms** still lists every form.

---

## Part B. Going back

### B1. Stop new applications on the new form

In wp-admin, **Pages**, open the new form page and set it to **Draft**.

**Check it worked:** the form page's address shows "Page not found" to a
visitor (try it in a private browser window).

Do **not** deactivate the plugin yet: applications already accepted must
still be delivered to the dashboard (see B4).

### B2. Put the old links and forms back

For the Careers page and each changed post: open it in wp-admin, open
**Revisions**, choose the revision noted in A2, and **Restore This
Revision**. If a page was built with the Divi builder and the revision does
not look right, put the old link or Contact Form 7 shortcode back by hand
from the list in A1.

**Check it worked:** on the live Careers page, each academic "Apply Now"
opens the Google Form, and each other post shows its Contact Form 7 form
again.

### B3. Turn the old forms back on

Google Form: **Responses** tab, turn **Accepting responses** back on.

**Check it worked:** send one test response to the Google Form and one to a
Contact Form 7 form with fake details, and see them arrive where they did
before. Then delete those two test entries.

### B4. Let the new form finish delivering

In wp-admin, **Tools > Application delivery**.

**Check it worked:** nothing is waiting. If some are waiting because the
dashboard is down, they are retried for about 45 hours; fix the dashboard or
use **Resend** later. Only when the list is empty, and if the manager wants
it, deactivate the plugin under **Plugins** (the outbox folder and its
contents stay on the server).

### B5. Tell HR

HR keeps using the dashboard for every application that already reached it.
New applications arrive through the old forms again until the switch-over is
repeated.

**Check it worked:** HR confirms they know where new applications are.

---

## Part C. When only the dashboard has a problem

The new form keeps applications safe in its outbox while the dashboard is
down, and retries for about 45 hours. A short outage does not need a
rollback.

### C1. The dashboard is down

On the dashboard server:

```bash
cd /opt/recruitment/local-frappe && docker compose up -d --wait && docker compose ps --format 'table {{.Service}}\t{{.Status}}'
```

**Check it worked:** all healthy or Up (guide 1, step 9), and
`https://<DASHBOARD_HOST>/login` opens. Waiting applications arrive within 5
minutes. If it cannot be fixed within a day, do Part B.

### C2. A dashboard update went wrong

Go back to the version before the update. You need the backup taken just
before the update (guide 1, "Updating the dashboard later").

Use the version you wrote down before the update (guide 1, "Updating the
dashboard later"). If it was not written down, this list helps find it:

```bash
cd /opt/recruitment && git log --oneline -10
```

Switch the files back to it, rebuild and restart:

```bash
git checkout <previous short code> && cd local-frappe && ./build.sh && docker compose up -d --wait
```

If the update changed the database (it ran `migrate`), also restore the
backup taken before the update: guide 7, step 6, point 4.

**Check it worked:** guide 1, step 13 shows the earlier app version, and the
HR screen works. When the problem is fixed, go forward again with
`git checkout main` and the update steps.

If the form plugin was updated at the same time, put the earlier plugin zip
back the same way (**Plugins > Add New Plugin > Upload Plugin**, replace).
