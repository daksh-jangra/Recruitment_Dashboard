# Phase 3, checkpoint 1: design and plan for the HR screen

Date: 2026-12-02. Branch: `phase3-checkpoint1` (from `main`, which includes
the form polish from `form-asterisks`, PR #8). Nothing committed yet. No app
code in this checkpoint. Local only, fake data only. Nothing was deployed.

## Summary

- **Mockups of every screen** are in `design/mockups/` (open
  `design/mockups/index.html`). Plain HTML and one shared stylesheet, fake
  data, no outside libraries, ready to edit in Claude Design.
- **Menu:** Home, Applications, Interviews, plus Settings for the HR Admin
  only (your decision, below).
- **Stages** are not menu items. They are tabs in the Applications list,
  buttons on the applicant page, and Select / Next round / Reject on the
  Interviews page (as agreed in chat).
- **Roles:** a proposed matrix for the 5 roles, with a recommendation to use
  4 (or 3) for a team of 2-3 people.
- **Technical approach:** checked against the Frappe 15.128.0 and HRMS
  15.64.10 source in the local containers. One surprise: the address `/hr` is
  already used by HRMS, so the HR screen will live at **`/hiring`**.

## 1. Screens and menu

| Screen | File | What it shows |
|---|---|---|
| Sign in | `login.html` | Email and password |
| Sign in - code | `login-code.html` | 6-digit code from a phone app (two-factor) |
| Home | `home.html` | Counts by stage, needs attention, today's interviews, quick links, applicants by job role |
| Applications | `applications.html` | Stage tabs, search, filters (role, CTET, B.Ed., experience, date), saved filters, sortable table with non-sensitive columns only |
| Applicant (HR view) | `applicant.html` | Candidate, personal details (hidden until Reveal), qualifications, experience, salary and notice, documents, declaration, stage buttons, notes, history |
| Applicant (Interviewer view) | `applicant-interviewer.html` | Limited details and the feedback form |
| Document viewer | `document.html` | File list by slot, preview, file details, download |
| Interviews | `interviews.html` | Decisions waiting (Select / Next round / Reject), upcoming interviews, schedule dialog |
| Settings (HR Admin) | `settings.html` | Job posts open/closed, HR team and their two-factor status |

Pop-up boxes are in the same files: Save filter (`applications.html#save-filter`),
Reject, On hold, Shortlist and Reveal (`applicant.html#reject` and so on),
Schedule interview (`interviews.html#schedule`). They open with a link and need
no JavaScript.

**Menu by role:**

| Role | Menu |
|---|---|
| HR Admin | Home, Applications, Interviews, Settings |
| HR Manager, HR Reviewer | Home, Applications, Interviews |
| Interviewer | My interviews |
| Auditor | Home, Applications, Audit log (read-only; not mocked, it is a plain table) |

### Editing the mockups

- All pages share `design/mockups/hr.css`. The colours are listed at the top
  of that file; change one there and every page follows.
- If Claude Design needs a single file per page, run
  `python3 design/bundle_mockups.py`. It writes copies with the styles built in
  to `design/standalone/` (not saved in git). Edit either version; the files
  you approve become the specification.
- Required fields have a red `*` with hidden "(required)" text for screen
  readers. Dashes are normal "-". The same rules as the form.
- Comments starting with `MOCKUP` in the HTML explain who sees what.
- The Applications page has a small mockup-only script so its stage tabs,
  search, filters, chips and sorting can be tried on the fake rows. The real
  screen does this on the server instead.
- To click through the pages in the Claude app's browser pane, start the
  `mockups` preview (`.claude/launch.json`, http://127.0.0.1:8095), or open
  `design/mockups/index.html` in Chrome.
- Screenshots (laptop 1366 px wide, tablet 820 px wide) are in
  `design/screenshots/`.

## 2. Role matrix (proposal for your approval)

Legend: **Yes**, **No**, **Own** = only candidates they interview.

| What | HR Admin | HR Manager | HR Reviewer | Interviewer | Auditor |
|---|---|---|---|---|---|
| Home with counts | Yes | Yes | Yes | No | Yes |
| Applications list (non-sensitive columns) | Yes | Yes | Yes | No | Yes |
| Name, email, position, qualifications, experience | Yes | Yes | Yes | Own (no email) | Yes |
| Salary and notice period | Yes | Yes | Yes | No | No |
| Personal details: date of birth, mobile, father's/husband's name, address (Reveal, recorded) | Yes | Yes | No | No | No |
| Documents: view and download (recorded) | Yes | Yes | Yes | Own: CV and qualification certificates only | No |
| Application record PDF | Yes | Yes | Yes | No | Yes (personal details masked) |
| Notes: read / add | Yes / Yes | Yes / Yes | Yes / Yes | No / No | Yes / No |
| History of the applicant | Yes | Yes | Yes | No | Yes |
| Stage moves | All | All | Screening only (see section 3) | None | None |
| Schedule, change, cancel interviews | Yes | Yes | Yes | No | No |
| Give interview feedback | Yes | Yes | No | Own | No |
| Select / Next round / Reject after interview | Yes | Yes | No | No | No |
| Saved filters (own) | Yes | Yes | Yes | No | Yes |
| Audit log (stage changes, document access, reveals) | Yes | Yes | No | No | Yes |
| Settings: open/close job posts, add HR people and roles | Yes | No | No | No | No |
| Regenerate the application record PDF (new version) | Yes | No | No | No | No |
| Delete one applicant on request (logged without personal data) | Yes | No | No | No | No |
| Desk (Frappe back office) | No | No | No | No | No |

Only the built-in **Administrator** account (setup and emergencies) uses Desk.

**Recommendation for a team of 2-3:**

- **Keep:** HR Admin (one person; also does all HR Manager work), HR Manager,
  Interviewer (teachers, coaches or principals who interview and give feedback),
  Auditor (only if someone such as management needs to check records without
  changing anything).
- **Drop:** HR Reviewer, unless a junior person will screen applications.
  It can be added later without changing anything else.
- Interviewers need their own sign-in, with two-factor like everyone else.

## 3. Stage rules (proposal)

**Stages:** New → Under review → Shortlisted → Interview → Selected → Offer
sent → Joined, plus Rejected and On hold.

| From | Allowed moves | Who |
|---|---|---|
| New | Under review, Rejected, On hold | Admin, Manager, Reviewer |
| Under review | Shortlisted, Rejected, On hold | Admin, Manager, Reviewer |
| Shortlisted | Interview (happens by itself when the first interview is scheduled), Rejected, On hold | Admin, Manager (Reviewer: schedule only) |
| Interview | Next round (stays Interview), Selected, Rejected, On hold | Admin, Manager |
| Selected | Offer sent, Rejected, On hold | Admin, Manager |
| Offer sent | Joined, Rejected (offer declined), On hold | Admin, Manager |
| On hold | Back to the stage it came from, Rejected | Admin, Manager (Reviewer if it came from New or Under review) |
| Rejected | Undo rejection, back to the previous stage, with a reason | Admin only |
| Joined | None (final) | - |

Rules:

- **Rejected needs a reason** (a fixed list, plus details when "Other" is
  chosen). The reason is for HR only and is never sent to the applicant.
- **Every change is recorded:** who, when, from, to and the reason. The record
  holds no personal details.
- **Stages cannot be skipped** (for example New straight to Interview).
  Shortlisting is one click.
- **The rules are checked on the server.** A button that is hidden on screen
  is also refused if someone calls the server directly. Tests will prove this
  for each role.

### Our Stage and HRMS's built-in status

- **Our Stage is a separate field** on the applicant (`hr_stage`). HRMS's
  `status` field (Open / Replied / Rejected / Hold / Accepted) is not renamed.
- **Where HRMS changes `status` by itself** (checked in the HRMS 15.64.10
  code):
  - a Job Offer that becomes Accepted or Rejected copies that to the applicant
    (`hrms/hr/doctype/job_offer/job_offer.py`);
  - creating an Employee from the applicant sets Accepted
    (`hrms/overrides/employee_master.py`).

  Nothing else changes it automatically. An Interview only offers a dialog in
  Desk.
- **Proposal:** in this phase we do **not** use HRMS Job Offers or create
  Employees, so HRMS never changes the status by itself. Our stage sets HRMS's
  status so that it stays sensible:

  | Our Stage | HRMS status |
  |---|---|
  | New, Under review, Shortlisted, Interview, Selected, Offer sent | Open |
  | On hold | Hold |
  | Rejected | Rejected |
  | Joined | Accepted |

- If HRMS ever does change the status (for example, if Job Offers are added
  later), our Stage stays as it is and the change is recorded in the history.

## 4. Technical approach

### Verified in the source (Frappe 15.128.0, HRMS 15.64.10)

| Topic | Approach | Evidence |
|---|---|---|
| **Address** | The screen lives at **`/hiring`** and `/hiring/...`. **`/hr/...` is already taken** by HRMS (its roster page), so we must not use it. `/hiring` is free today (404). | `hrms/hooks.py:80-83`; `frappe/website/path_resolver.py:196-211` |
| **Serving the pages** | Our app adds `www/hiring.html` and `www/hiring.py` (with `no_cache = 1`) and a `website_route_rules` entry sending `/hiring/<path:app_path>` to it. No changes to Frappe, ERPNext or HRMS. | `frappe/website/page_renderers/template_page.py:22-60` |
| **Blocking Desk** | Our HR roles have "Desk access" switched off. Frappe then treats HR users as "Website Users", and Frappe's own code refuses them at `/app`. | `frappe/core/doctype/user/user.py:310-336`; `frappe/www/app.py:21-24` |
| **After sign-in** | A Website User is sent to the role's home page. We set it to `/hiring` (role home page or the `role_home_page` hook). Clear the cache after changing it. | `frappe/auth.py:189-193`; `frappe/website/utils.py:107-154` |
| **Calling our methods** | The screen calls our own `@frappe.whitelist()` methods. Website Users may call them; the only built-in checks are "whitelisted" and "not a guest", so **each method checks the role itself**. | `frappe/__init__.py:883-891`; `frappe/handler.py:102-113` |
| **CSRF (forged requests)** | Frappe puts a security token into our pages (`frappe.csrf_token`). Our script sends it as `X-Frappe-CSRF-Token`. Frappe checks it **only on POST** (and PUT, DELETE, PATCH), so every method that changes something is POST-only (`methods=["POST"]`), and GET methods only read. | `frappe/website/page_renderers/base_template_page.py:18-22`; `frappe/auth.py:90-104` |
| **No back doors** | HR roles get **no** direct permission on Job Applicant, Interview, File or our tables. Frappe's general data addresses (`/api/resource/...`, `frappe.client.get_list`, form loading, search, print view) all check those permissions, so they refuse HR users. Our methods read the data on the user's behalf and return only the fields the role may see. | `frappe/client.py:68-184`; `frappe/api/v1.py:79`; `frappe/desk/form/load.py:36-45`; `frappe/www/printview.py:123` |
| **Private files** | Files stay private. Direct `/private/files/...` links are refused unless the user owns the file or can read the record it belongs to; HR users can do neither. Documents are shown only through our method, which checks the role, records the view and sends the file. | `frappe/utils/response.py:293-305`; `frappe/core/doctype/file/file.py:1082-1130` |
| **Showing a document** | Our method returns the file bytes with a download name based on the reference (never the applicant's original file name). PDFs and images are shown in the browser; any other type is always downloaded, never shown, as Frappe itself does. | `frappe/utils/response.py:91-177, 308-322` |
| **Two-factor sign-in** | Frappe's sign-in supports a 6-digit code from a phone app. It is switched on in System Settings plus a tick on each HR role, and it works for Website Users on the normal sign-in page. The method (phone app, SMS or email) is one choice for the whole site; we use the phone app. The first set-up link is sent by email, so local email (fake mail catcher) is needed first. | `frappe/twofactor.py:45-125, 218-252`; `frappe/auth.py:137-157` |
| **History** | Frappe's automatic change history is **off** for Job Applicant, and HRMS writes the status without recording it. So we keep **our own history table** for stage changes, document views and reveals. | `frappe/model/document.py:1356, 1467-1485` |
| **Rate limits** | Frappe's `rate_limit` decorator exists in this version and will limit Reveal and downloads. | `frappe/rate_limiter.py:105-111` |
| **Interviews** | We reuse HRMS's Interview, Interview Round and Interview Feedback to store interviews. HRMS rules we must meet: interviewers are Frappe users; a round needs a list of skills to rate; feedback needs a rating per skill and a result; feedback cannot come before the interview date; one interview per round per applicant. | `hrms/hr/doctype/interview/interview.py:19-58`; `interview_feedback.py:25-84` |
| **Reminders and .ics** | HRMS emails reminders **to interviewers only**, never builds an `.ics` file, and its reminder timing looks broken (it compares a date with a time). We send our own invitations and reminders with an `.ics` file. | `hrms/hr/doctype/interview/interview.py:130-132, 216-260` |

### How the screen is built (proposal)

- **No frontend framework.** Each screen is the approved mockup HTML, copied
  almost line for line into our app, with the fake rows taken out. A small
  plain JavaScript file per screen fetches data from our methods and fills it
  in, writing it as plain text (never as HTML), so applicant data can't inject
  code into the page.
- **Why:** your later edits to a mockup can be carried over almost directly.
  There is no build step, and no framework to keep updated. The permission rules
  live in the server methods, which tests can call directly for each role.
- `hr.css` from the mockups becomes the screen's stylesheet. The fonts
  (Open Sans, Montserrat, both free to use) are served by our app, not
  loaded from Google.

### Sign-in

- **Proposal:** use Frappe's own sign-in page (`/login`), restyled to look like
  the mockup, rather than building our own. It already handles passwords,
  two-factor codes, lock-outs and password reset. Building our own would copy
  security-critical code for no gain.
- The exact restyling method is TODO(verify) below.

### TODO(verify), to check in the checkpoint that needs it

1. **Restyling `/login`** (checkpoint 2): how far its look can be changed from
   our app (for example a site-wide stylesheet hook or website settings)
   without changing Frappe. Fallback: Frappe's standard look with our logo and
   colours.
2. **A signed-in test as an HR user** (checkpoint 2): all checks so far were
   done by reading code and probing as a guest. Checkpoint 2 adds tests that
   sign in as each role and try `/app`, `/api/resource/Job Applicant`,
   `reportview.get`, `getdoc`, `/printview` and `/private/files/...`.
3. **Other website pages** (checkpoint 2): ERPNext and HRMS show some portal
   pages to Website Users (for example `/me`). Some data types also give the
   "All" role access by default (Expense Claim, Leave Application, Sales
   Invoice, Contact, Address, File); each has its own filters. Checkpoint 2
   will list every page an HR user can reach, and redirect or block what isn't
   needed.
4. **Interview rounds and job designations** (checkpoint 5): HRMS requires a
   round's designation to match the applicant's. Check how our Job Openings are
   set up and choose rounds without a designation if needed.
5. **ClamAV memory** (checkpoint 4): the virus scanner typically needs about
   1-1.5 GB of extra memory once its virus list is loaded. Confirm the figure
   with the pinned version.

## 5. Data notes

- **The applicant's email is already stored in the dashboard.** Phase 2's
  ingest saves it in HRMS's required email field (`email_id`), and the
  mobile number in `phone_number`. So emails (receipt, shortlist, interview,
  rejection, offer) can be sent without any change to the form. **Please
  confirm you are happy to keep the email there** (this was the deferred
  question). The emails contain only the reference number and non-sensitive
  details.
- **Sensitive fields** (date of birth, mobile, address, father's/husband's
  name) are never in lists, saved filters, exports, emails or logs. On the
  applicant page they are hidden until an HR Admin or Manager presses Reveal,
  which records the user, time, reference and IP address.
- **Same file in two slots:** Frappe keeps identical files once, so two slots
  can point to the same file. The screen lists documents **by slot**, from the
  applicant's slot fields, so each slot still shows. A note such as "same file
  as Mark sheets" appears (see the mockup).
- **Original file names are never shown or stored** (as today); downloads are
  named after the reference.

## 6. Assumptions and questions for you

1. **Menu:** Home, Applications, Interviews, and Settings for the HR Admin
   only. Without Settings, opening and closing posts and adding HR people
   would need the technical Administrator in Desk. Keep Settings?
2. **Roles:** keep HR Admin, HR Manager, Interviewer and Auditor, and drop HR
   Reviewer for now?
3. **Auditor:** read-only access to records, history and the audit log, but
   **no documents and no salary**. Right?
4. **Interviewers** see only their own candidates: qualifications, experience,
   the CV and qualification certificates. No email, salary, photo or notes.
   Show Class X too?
5. **Reveal:** even HR Admin and HR Manager see personal details only after
   pressing Reveal (recorded). Or should those two roles see them straight
   away (each view still recorded)?
6. **New → Under review:** a button (as in the plan) or automatic when an HR
   person first opens the application?
7. **Rejection reasons:** the list in the Reject box. Add or remove any?
8. **Emails on stage changes:** the Reject and Shortlist boxes have a ticked
   "send the standard email" option. Ticked by default, or unticked?
9. **Closing a post in Settings** only affects the dashboard. The website form
   has its own list of posts. Keeping the two in step is still an open
   decision (from phase 2).
10. **The applicant's email stays in the dashboard** (section 5).
11. **Screen address `/hiring`**, because `/hr` is taken by HRMS. Any other
    preference (for example `/recruit`)?

## 7. Decisions (2026-12-02, after checkpoint 1 was approved)

The project owner answered "all as suggested" to section 6:

| # | Decision |
|---|---|
| 1 | Keep **Settings** (HR Admin only). |
| 2 | **4 roles:** HR Admin, HR Manager, Interviewer, Auditor. HR Reviewer is dropped for now and can be added later. |
| 3 | **Auditor:** read-only records, history and audit log; no documents, no salary. |
| 4 | **Interviewers:** own candidates only; no Class X row; no email, salary, photo or notes. |
| 5 | **Reveal** is required for HR Admin and HR Manager to see personal details; each reveal is recorded. |
| 6 | **New → Under review happens automatically** when an HR person first opens the application (recorded in the history). This replaces the button proposed in section 3. |
| 7 | Rejection reasons as in the mockup. |
| 8 | "Send the standard email" is **ticked by default** on Shortlist and Reject. |
| 9 | Closing a post in Settings vs the website form's list: **still open**, decided later. |
| 10 | The applicant's **email stays** in the dashboard. |
| 11 | The screen address is **`/hiring`**. |

**Role names (found in checkpoint 2).** The local site already has
Frappe/ERPNext/HRMS roles called "HR Manager", "HR User", "Interviewer" and
"Auditor". All of them have Desk access and many back-office permissions. Our
roles therefore use their own internal names. The screen still shows the
short labels:

| Shown on screen | Internal role | Desk access |
|---|---|---|
| HR Admin | Hiring Admin | No |
| HR Manager | Hiring Manager | No |
| Interviewer | Hiring Interviewer | No |
| Auditor | Hiring Auditor | No |

HR users must never be given the built-in roles above.

## Files in this checkpoint

| File | Purpose |
|---|---|
| `design/mockups/*.html`, `design/mockups/hr.css` | The mockups (10 pages, 1 stylesheet) |
| `design/bundle_mockups.py` | Makes single-file copies in `design/standalone/` |
| `design/screenshots/*.png` | 13 laptop and 5 tablet screenshots |
| `docs/phase3_checkpoint1_plan.md` | This document |
| `.gitignore` | Ignores `design/standalone/` |

No app code, tests or containers were changed, so the existing tests are
unaffected.
