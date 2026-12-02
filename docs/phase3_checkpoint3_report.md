# Phase 3, checkpoint 3: Applications list and applicant page

Date: 2026-12-02. Branch: `phase3-checkpoint3` (from `phase3-checkpoint2`,
which is committed locally but not pushed). Nothing in this checkpoint is
committed yet. Local only, fake data only. Nothing was deployed.

## Summary

| Goal | Result |
|---|---|
| Applications list matching the mockup | **Yes.** Stage tabs with counts, search, filters (job role, CTET, B.Ed., experience, date applied), sorting, 25 per page |
| Applicant page matching the mockup | **Yes.** Candidate, personal details (Reveal), qualifications, experience, salary, documents (list only), declaration, notes, history |
| Each role gets only its fields, enforced by the server | **Yes.** The Auditor's replies never contain salary or personal details; the Interviewer gets nothing yet |
| Tests proving it, through the API | **Yes.** 134 new checks, all passing |

## Screenshots

In `design/screenshots/cp3/`:

| File | Shows |
|---|---|
| `01-hr-admin-applications.png` | The list, "All active" tab |
| `02-hr-manager-filtered.png` | Filters in use (CTET yes, 2+ years, last 30 days) with removable chips |
| `03-auditor-applications.png` | Auditor, "Rejected" tab |
| `04-hr-manager-applicant.png` | Applicant page, HR Manager: personal details hidden |
| `05-hr-manager-reveal-dialog.png` | The Reveal confirmation |
| `06-hr-manager-after-reveal.png` | After Reveal: details shown, and the reveal appears in the history |
| `07-auditor-applicant.png` | Same applicant as Auditor: no personal details box, no salary, no note box |
| `08-interviewer-blocked.png` | Interviewer typing the applicant address: refused |
| `09-hr-manager-list-phone.png` | The list on a phone |

## What was built

1. **Applications list.**
   - Only non-sensitive columns: reference, name, job role, stage, experience,
     CTET, B.Ed., highest qualification, date applied.
   - Filters and the page number are kept in the address, so the Home links
     (for example "Under review") open the right tab, and the browser's Back
     button works.
   - Search covers the name and the reference.
2. **Applicant page.** What each role receives from the server:

   | Section | HR Admin / HR Manager | Auditor |
   |---|---|---|
   | Candidate (name, email, post, talent pool) | Yes | Yes |
   | Personal details | Only after **Reveal** | Never sent |
   | Qualifications, experience, declaration | Yes | Yes |
   | Salary and notice period | Yes | Never sent |
   | Documents (names and sizes only) | Yes | Yes |
   | Notes | Read and add | Read only |
   | History | Yes | Yes |

3. **Reveal.**
   - Each reveal is recorded with the user, time, applicant and IP address.
   - Limited to 20 reveals per person per 10 minutes.
   - The details hide again when you leave the page.
4. **Notes.**
   - Up to 2,000 characters.
   - A note that looks like it contains a phone number (10 or more digits) is
     refused with a message.
5. **New → Under review on first open** (decision 6).
   - Only for HR Admin and HR Manager. The Auditor opening an application
     changes nothing.
   - Recorded in the history ("moved by …").
   - Safe when two people open the same application at the same moment: one
     move, recorded once (tested with 5 at once).
6. **History table and notes table** (new). Only our server methods write
   to them; no role can reach them through Frappe's general data API.
7. **60 more fake applicants** spread across 11 job roles and every stage,
   with CTET and B.Ed. both yes and no and some freshers (created by
   `setup-site.sh`, on `seed.NN@example.test` addresses).

## Security details worth knowing

- **Applicants are identified by their `SQF-…` reference everywhere** on the
  screen and in addresses. 73 older fake records use an email address as
  their internal ID (from tests that ran before the form sent references).
  Using the reference keeps emails out of addresses, browser history and
  server logs.
- **Opening a page can never change data by itself.** The automatic move to
  "Under review" is a separate request that needs the anti-forgery token, so
  another website cannot trigger it with a hidden link.
- **The browser tab shows the reference, not the applicant's name**, so names
  stay out of browser history.

## Test results (all passing)

| Suite | Result |
|---|---|
| **New:** list and applicant page (`local-frappe/tests/test_hiring_applications.py`) | 134 passed |
| HR screen sign-in and blocking (`local-frappe/tests/test_hiring_access.py`) | 178 passed |
| Dashboard unit tests (8 new) | 82 passed |
| Dashboard ingest test | 77 passed |
| Local dashboard checks | 41 passed |
| Form plugin tests | 38 passed |
| Local WordPress checks | 20 passed |
| Website → dashboard end-to-end | 54 passed |

### What the new test checks, for HR Admin, HR Manager and Auditor

- List rows have exactly the allowed columns, and no emails, phone numbers,
  relatives' names or addresses appear anywhere in the reply.
- The total, every tab count and 15 filter/search combinations match the
  database. The test works these out on its own, not with the screen's code.
- Sorting and paging work.
- 11 bad or unknown filter values are refused.
- Search text is never run as database code, and `%` is not a wildcard.
- The applicant page sends exactly the role's sections. Nothing personal is
  sent before Reveal, and the Auditor gets no salary.
- An unknown reference, a badly formed one, or an old record's email gives
  "not found".
- Reveal and notes work for HR Admin and HR Manager.
  - The reveal is recorded once, with an IP address.
  - The Auditor's attempts are refused and record nothing.
  - A wrong anti-forgery token is refused.
- Empty, over-long and phone-number notes are refused, and notes are shown as
  plain text.
- Automatic Under review behaves as described above.
- The Interviewer, a user with no HR role and a signed-out visitor are refused
  all 5 methods.

The test puts its two fake applicants (seed.01 and seed.02) back to "New"
before and after it runs, so it can be run again.

### How to run it

```sh
local-frappe/setup-site.sh
```

```sh
python3 local-frappe/tests/test_hiring_applications.py
```

## Assumptions and decisions to check

1. **Records without an `SQF-` reference are left out** of the HR screen and
   the Home counts. Only applications that came through the form are shown.
   **Done after approval:** at your request, the 73 old fake records (from
   phase 2 testing) and their files were deleted from the local database,
   including 27 leftover files that no record pointed to. All tests still pass.
2. **The list is full of identical test applicants** ("Asha Testkumari",
   "Zqxfake Testperson…"). The end-to-end tests add these each time they run.
   They are fake, but they crowd the first pages.
3. **CTET and B.Ed. show "Yes" or "No"** for every post. The mockup showed "-"
   for posts where they don't apply. The form does not record which posts need
   them, so "No" is shown.
4. **"Highest qualification"** = post-graduation, else graduation, else
   Class XII.
5. **Experience "up to 5 years"** includes 5 years 11 months.
6. **Reveal limit: 20 per person per 10 minutes.**
7. **The note check** refuses 10 or more digits in a row (spaces and dashes
   allowed in between), so a long number such as an ID would also be refused.
8. **The IP address recorded for a reveal** is the one the local web server
   passes on. On a real server, the proxy setup must make sure it cannot be
   faked. TODO(verify) when deployment is planned.
9. **The Auditor sees "Personal details revealed" entries in the history**
   (who and when, not the details). The Auditor's job is checking records, so
   I think that is right.
10. **Not in this checkpoint**, as agreed:
    - opening documents, the signature image and the application record PDF
      (checkpoint 4);
    - stage buttons (checkpoint 5);
    - saved filters (checkpoint 6);
    - the Interviewer's applicant view (checkpoint 5, once interviews exist).
