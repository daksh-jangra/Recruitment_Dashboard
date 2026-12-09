# Careers application form specification

> **Changed 2026-12-09 (manager's compact layout, plugin 0.6.0).** Where this
> document disagrees, the summary in `docs/design.md` ("Compact layout")
> wins: Subjects, Post held, Expected CTC and the typed declaration name were
> removed; Father's / Husband's name is optional; qualifications and work
> experience are tables with "+ Add" rows; the form uses the full page width.

**Status: Approved (checkpoint 1, 2026-12-01).** Open questions marked
**[Decide]** (section 16) use the proposed defaults in this document until HR
answers them; any answer that changes a field is recorded here before the
plugin is changed. Items marked `TODO(verify)` still need a technical check
before implementation.

## 1. Scope and principles

- One application form for every role on the Careers page
  (`https://seqfast.com/?page_id=55452`). It replaces the Google Form used by
  the academic posts and the per-post Contact Form 7 forms used by sports,
  operations, and technology posts.
- Built as our own WordPress plugin in `wp-plugin/`. It does not depend on
  Contact Form 7 or on the dashboard backend (Frappe or custom).
- **Server-side validation is authoritative.** Browser checks (HTML attributes
  and optional JavaScript) only help the applicant; every rule below is
  enforced again on the server, and the server decides which sections apply
  from the selected job, never from hidden fields sent by the browser.
- **Aadhaar is never collected**: no field, no upload slot, no hint text that
  asks for it, and no Aadhaar in test fixtures. Applicants are told not to
  upload Aadhaar cards (section 9).
- Data minimisation: no gender, religion, caste/category, marital status,
  photo-ID numbers, or bank details are collected. Add a field only when HR
  names a hiring decision that needs it.
- No applicant PII in logs or emails. Logs may contain the submission UUID,
  reference number, job ID, outcome code, and timing only.
- Accepted submissions are written to a private, non-public outbox (section
  12). Sending them to the dashboard is a later phase.
- The form must work without JavaScript (section 13).

## 2. Applicant journey

1. Applicant clicks **Apply** on a job post or the Careers page. The link
   carries the job ID (for example `?job=<id>`), which pre-selects the
   position.
2. The form page shows a short "Before you start" box: what documents are
   needed, accepted formats (PDF, JPG, PNG), the 5 MB per-file limit, and an
   estimate of the time needed (about 15 minutes).
3. The applicant fills sections 3–10 on one page and clicks **Submit
   application**.
4. On a validation failure the same page is shown again with an error summary
   at the top and an inline error under each field (section 11). Typed values
   are kept; files must be re-selected (browsers cannot refill file inputs —
   see **[Decide]** Q10).
5. On success the browser is redirected to a confirmation page (section 14).
   Refreshing or re-submitting does not create a second application.

## 3. Section A — Position

| # | Field | Required | Input | Rules |
|---|---|---|---|---|
| A1 | Position applied for | Yes | Drop-down of open positions, grouped by category (Academics, Sports, Operations, Technology); pre-selected from `?job=`. The 64 posts were taken from the live Careers page on 2026-12-01 (`docs/positions_from_live_site.md`); HR to confirm. A post with its own age limit shows it under the drop-down. | Must be an ID from the plugin's list of **open** positions. Closed, unknown, or tampered IDs are rejected. The job title shown at submission is stored as a snapshot with the ID. |

Each position in the plugin's job list carries:

- `id`, `title`, `open` (yes/no)
- `category`: `academic`, `sports`, `operations`, or `technology`
- `bed_ctet`: `hidden`, `optional`, or `required` — controls section D's
  teaching rows (proposed defaults in section 6.2)
- `required_documents`: list of document types (section 9)

The list of positions and their categories is maintained by HR in wp-admin
(or a config file in this phase). The exact titles of the 18 academic posts
and ~40 sports/operations/technology posts have not been copied into this
document; they will be entered from the live site with HR's confirmation.

## 4. Section B — Personal details

| # | Field | Required | Input | Rules |
|---|---|---|---|---|
| B1 | Full name | Yes | Text | 2–140 characters after trimming. Letters (any script), spaces, `.` `'` `-`. Must contain at least one letter. Internal spaces collapsed. |
| B2 | Date of birth | Yes | Date (`YYYY-MM-DD`; `DD/MM/YYYY` also accepted on the server and normalised) | Real calendar date. Age in completed years on the submission date must be within the post's range. Default 18–70; posts on the Careers page with an age limit use it ("Below 40" = at most 39; Multi-Tasking Staff 18–25). Out of range: "This post is open to applicants aged 18 to 39. Check your date of birth or choose another post." (**[Decide]** Q7 — cut-off date to be confirmed by HR.) |
| B3 | Father's / Husband's name | Yes | Text | Same rules as B1. |
| B4 | Mobile number | Yes | Tel | Indian mobile: optional `+91` or leading `0`, then 10 digits starting 6–9. Spaces and hyphens ignored. Stored as `+91XXXXXXXXXX`. (International numbers: **[Decide]** Q8.) |
| B5 | Email address | Yes | Email | ≤ 140 characters (the size of the HR dashboard's email field); one `@`; local part ≤ 64; domain with at least one dot. Stored trimmed; domain lower-cased. |
| B6 | Confirm email address | Yes | Email | Must equal B5 (case-insensitive). Not stored. |

## 5. Section C — Address

Proposed as structured fields so HR can filter by city/state; it is combined
into one address text if a single field is needed later (**[Decide]** Q9).

| # | Field | Required | Input | Rules |
|---|---|---|---|---|
| C1 | Address line 1 | Yes | Text | 1–200 characters. |
| C2 | Address line 2 | No | Text | ≤ 200 characters. |
| C3 | City / town | Yes | Text | 1–100 characters. |
| C4 | State / union territory | Yes | Drop-down | One of India's 28 states and 8 union territories. |
| C5 | PIN code | Yes | Text (numeric keypad) | Exactly 6 digits, first digit 1–9. |

## 6. Section D — Educational qualifications

### 6.1 Row fields

Every qualification row has the same five fields:

| Field | Required in a filled row | Rules |
|---|---|---|
| Qualification / degree | Yes | 1–140 characters. Pre-filled and read-only for Class X, Class XII, and CTET; typed for others (for example "B.Sc. Physics", "M.A. English", "B.P.Ed."). |
| Board / institute / university | Yes | 1–140 characters. |
| Passing year | Yes | Whole number from 1950 to the current year + 1 (the "+1" allows results awaited — **[Decide]** Q11). |
| Percentage / grade | Yes | 1–32 characters. Either a percentage `0–100` with up to 2 decimals and optional `%`, a CGPA such as `8.2/10`, or a grade/result text (letters, digits, `+ - . /` and spaces, for example `A1`, `First Division`, `Qualified`). |
| Subjects | Optional for Class X; required for all other rows | ≤ 500 characters. |

A row is "filled" if any of its fields has a value. A partly filled optional
row is an error (each missing field is reported), never silently dropped.

### 6.2 Rows and when they appear

| Row | Shown for | Required | Notes |
|---|---|---|---|
| Class X | All posts | Yes | |
| Class XII / Diploma | All posts | Yes (**[Decide]** Q12) | |
| Graduation | All posts | Yes for academic posts; optional otherwise (**[Decide]** Q12) | |
| Post graduation | All posts | Optional | Required for PGT posts if HR confirms (**[Decide]** Q12). |
| B.Ed. | Posts with `bed_ctet` ≠ `hidden` | Per post (`optional`/`required`) | Teaching-only section. |
| CTET | Posts with `bed_ctet` ≠ `hidden` | Per post | "Subjects" holds the paper and subject (for example "Paper II — Mathematics & Science"). "Percentage / grade" holds the score or "Qualified". |
| Additional qualifications | All posts | Optional, 0–5 rows | For example certificates, coaching licences, state TETs, NIS/sports diplomas. |

Proposed `bed_ctet` defaults: `required` for PGT and TGT posts; `optional` for
Yoga Teacher and the other academic posts (Wardens, Lab Assistant, Project
Lead); `hidden` for sports, operations, and technology posts (**[Decide]**
Q13).

**Conditional rule enforced on the server:** when the selected post has
`bed_ctet = hidden`, any B.Ed./CTET values in the request are discarded and
not stored. When it is `required`, missing rows are errors even if the browser
hid them.

### 6.3 Cross-row checks

- Passing years must not decrease in the order Class X → Class XII →
  Graduation → Post graduation (equal years allowed for XII/Graduation only if
  HR wants to allow integrated programmes — default: XII must be later than X;
  later rows must be the same year or later).
- Class X passing year must be at least 13 years after the birth year.

## 7. Section E — Work experience

| # | Field | Required | Input | Rules |
|---|---|---|---|---|
| E0 | I am a fresher (no work experience) | — | Checkbox | If ticked, experience rows must be empty. If not ticked, at least one row is required. |

Each experience row (0–10 rows; JavaScript can add/remove rows, and without
JavaScript 3 blank rows are shown):

| Field | Required in a filled row | Rules |
|---|---|---|
| Designation | Yes | 1–140 characters (meaning vs "post held": **[Decide]** Q14). |
| Organisation | Yes | 1–140 characters. |
| Post held | Yes | 1–140 characters. |
| From | Yes | Month and year (`YYYY-MM`). Not in the future; not before the applicant's 14th birthday. |
| To | Yes unless "I currently work here" is ticked | Month and year; not before From; not in the future. |
| I currently work here | — | Checkbox. At most one row may be ticked. |
| Total | Not entered | Calculated on the server in years and months (inclusive of both months; current job counted to the submission month) and shown read-only by JavaScript. Any value sent by the browser is ignored. |

The sum of all rows is calculated on the server and stored as "Total
experience"; overlapping periods are not merged (each row is counted as
given) — **[Decide]** Q15.

## 8. Section F — Current employment (pending)

The current CF7 forms ask for current employer, designation, current CTC,
expected CTC, notice period, location, and years of experience. Employer,
designation, location, and years of experience are now covered by sections C
and E. Whether to keep the rest is **[Decide]** Q5. If kept:

| Field | Required | Rules |
|---|---|---|
| Current CTC (LPA — lakh rupees per annum) | Only if currently employed | Number only, 0–1000, up to 2 decimal places (for example 6 or 6.5). Units such as "LPA", "lakh" or "₹" are not typed; the label shows the unit. Phones show the number keypad with a decimal point. Stored as a number in LPA. |
| Expected CTC (LPA) | Yes | Same rules. |

*CTC unit decided 2026-12-01 (from checkpoint 4 finding F12): ask in LPA,
value numeric. Replaces the earlier whole-rupees rule.*
| Notice period | Only if currently employed | Drop-down: Immediate, 15 days, 30 days, 60 days, 90 days, More than 90 days. |

## 9. Section G — Documents

Global rules:

- Accepted types: **PDF, JPG/JPEG, PNG** only. The server checks the actual
  file content (magic bytes), not just the extension or browser-supplied type,
  and the content type must match the extension.
- **Maximum 5 MB per file**, defined as 5,000,000 bytes to match the existing
  ingest contract (`RECRUITMENT_MAX_UPLOAD_BYTES` in `docs/ingest_api.md`).
  Empty files are rejected.
- At most **10 files** and **20,000,000 bytes in total** per application, so a
  complete application stays below the ingest contract's 25 MiB request limit
  with room for the payload (**[Decide]** Q10).
- Password-protected or encrypted PDFs are rejected (the dashboard cannot scan
  or preview them). `TODO(verify)`: choose a dependable way to detect this in
  PHP without a new runtime dependency, or drop the rule.
- Original filenames are kept only as metadata in the outbox record, never in
  logs or as stored filenames. Files are stored under random names.
- Help text: "Do not upload your Aadhaar card or any document showing your
  Aadhaar number."

Proposed document slots (**[Decide]** Q4 for the required set per role):

| Slot | Proposed requirement | Types | Files |
|---|---|---|---|
| CV / résumé | Required for all posts | PDF | 1 |
| Recent photograph | Required for all posts | JPG, PNG | 1 |
| Class X & XII mark sheets | Required for academic posts; optional otherwise | PDF, JPG, PNG | up to 2 |
| Degree / PG certificates | Optional | PDF, JPG, PNG | up to 2 |
| B.Ed. / CTET certificates | Shown when `bed_ctet` ≠ `hidden`; required when B.Ed./CTET row is required | PDF, JPG, PNG | up to 2 |
| Experience / relieving letters | Optional | PDF, JPG, PNG | up to 2 |

The signature (section 10) does not count toward these slots but does count
toward the 10-file and 20 MB totals.

**Server limits (checked 2026-12-01, decided 2026-12-01):** the live host's
web PHP has `upload_max_filesize` 12M, `post_max_size` 12M, and
`max_file_uploads` 20, and no Apache `LimitRequestBody` was found. The
per-file (5 MB) and file-count (11) limits fit, but a full 20 MB application
does not fit in 12M. **Decision: keep the 20 MB total; `post_max_size` on the
live host must be raised to 25M by the server administrator before go-live.**
This project makes no changes to the live server. The local Docker site uses
25M. Until the live change is made, any submission over 12M is discarded by
PHP; the form must detect that (empty POST with a request body larger than
`post_max_size`) and show error G-ERR-TOTAL instead of a blank page.

## 10. Section H — Declaration and signature

| # | Field | Required | Rules |
|---|---|---|---|
| H1 | Declaration text | Shown, not entered | Fixed text with a version ID (for example `decl-2026-12-v1`). The server stores the exact text and version shown, taken from its own copy, not from the request. |
| H2 | I accept the declaration | Yes | Checkbox must be ticked. |
| H3 | Type your full name | Yes | Must match B1 ignoring case and extra spaces (same rule as the existing ingest validator). |
| H4 | Signature | Yes | Drawn on screen or uploaded image — **[Decide]** Q3. Either way it is stored as one PNG or JPG, ≤ 5 MB, and must not be blank. |
| H5 | Talent-pool consent | No | "Keep my application on file for 24 months for other suitable openings." Unticked by default. Needed because `docs/design.md` makes retention of rejected applications depend on this consent (**[Decide]** Q6). |
| H6 | Privacy notice | Shown, not entered | Short notice: who processes the data, why, retention, contact for deletion requests (**[Decide]** Q6). |

**Draft declaration text (for HR/legal to approve, Q2):**

> I declare that the information I have given in this application and the
> documents I have uploaded are true, complete, and correct to the best of my
> knowledge. I understand that if any information is found to be false or
> misleading, my application may be rejected or, if I am appointed, my
> appointment may be cancelled. I consent to Sequoia Fitness and Sports
> Technology using this information and these documents to assess my
> application.

## 11. Validation behaviour and error messages

- All errors are collected in one pass and shown together: an error summary
  at the top ("There are 3 problems with your application") with links to each
  field, plus the message under the field. Fields with errors get
  `aria-invalid="true"` and are linked to their message with
  `aria-describedby`.
- Messages never echo what the applicant typed (avoids reflecting PII or
  markup) and never reveal server internals.
- Text input is trimmed; control characters are rejected; HTML is not
  allowed in any field (input is validated, and all output is escaped).
- Unknown request fields are ignored and not stored.

| Code | Trigger | Message |
|---|---|---|
| A-ERR-JOB | No position / unknown or closed position | Select the position you are applying for. |
| B-ERR-NAME | Missing or invalid full name | Enter your full name using letters, spaces, full stops, apostrophes or hyphens. |
| B-ERR-DOB | Missing / invalid date | Enter your date of birth as a real date, for example 15/08/1995. |
| B-ERR-DOB-AGE | Under 18 or over 70 | You must be between 18 and 70 years old to apply. |
| B-ERR-PARENT | Missing or invalid father's/husband's name | Enter your father's or husband's name. |
| B-ERR-MOBILE | Missing / invalid | Enter a 10-digit Indian mobile number, for example 98765 43210. |
| B-ERR-EMAIL | Missing / invalid | Enter an email address in the format name@example.com. |
| B-ERR-EMAIL-MATCH | Confirmation differs | The email addresses do not match. |
| C-ERR-LINE1 / C-ERR-CITY | Missing | Enter your address. / Enter your city or town. |
| C-ERR-STATE | Missing / not in list | Select your state or union territory. |
| C-ERR-PIN | Not 6 digits / starts with 0 | Enter a 6-digit PIN code. |
| D-ERR-REQUIRED | Required row empty | Enter your {row} details. (for example "Enter your Class XII details.") |
| D-ERR-FIELD | Missing field in a filled row | Enter the {field} for {row}. |
| D-ERR-YEAR | Year outside range | Enter a passing year between 1950 and {max}. |
| D-ERR-YEAR-ORDER | Years out of order | The passing year for {row} cannot be earlier than {previous row}. |
| D-ERR-GRADE | Invalid percentage/grade | Enter a percentage (0-100), a CGPA such as 8.2/10, or a grade. |
| D-ERR-TOO-MANY | More than 5 additional rows | You can add up to 5 additional qualifications. |
| E-ERR-NONE | Not fresher and no rows | Add your work experience, or tick "I am a fresher". |
| E-ERR-FRESHER | Fresher ticked and rows filled | Untick "I am a fresher" or remove your work experience. |
| E-ERR-FIELD | Missing field in a filled row | Enter the {field} for experience {n}. |
| E-ERR-DATES | To before From, or a future date | Experience {n}: the end date must be after the start date and not in the future. |
| E-ERR-CURRENT | More than one current job | Only one job can be marked as your current job. |
| G-ERR-MISSING | Required document missing | Upload your {document}. |
| G-ERR-TYPE | Content not PDF/JPG/PNG, or content/extension mismatch | {document} must be a PDF, JPG or PNG file. |
| G-ERR-SIZE | File > 5,000,000 bytes | {document} is larger than 5 MB. Upload a smaller file. |
| G-ERR-EMPTY | Zero-byte or unreadable file, including an incomplete PDF (no `startxref` near the end) | {document} is empty or could not be read. Upload it again. |
| G-ERR-ENCRYPTED | Password-protected PDF | {document} is password-protected. Upload a version without a password. |
| G-ERR-TOTAL | Over 10 files / 20 MB total, or PHP discarded the POST | Your files are too large in total. Upload files totalling no more than 20 MB. |
| H-ERR-ACCEPT | Declaration not ticked | Tick the box to accept the declaration. |
| H-ERR-TYPED | Typed name missing or not matching B1 | Type your full name exactly as entered above. |
| H-ERR-SIGNATURE | Missing / blank / invalid signature | Add your signature. |
| X-ERR-EXPIRED | Form token missing, invalid, or expired | This form has expired. Check your details, re-select your files and submit again. |
| X-ERR-RATE | Too many submissions from one IP | Too many attempts. Please wait 15 minutes and try again. |
| X-ERR-SERVER | Outbox write or file storage failed | We could not save your application. Nothing has been submitted. Please try again later. |

(`{row}`, `{field}`, `{document}` and `{n}` are fixed labels or row numbers
from the form, never applicant input.)

## 12. Recorded server-side (not shown as fields)

| Item | Source |
|---|---|
| Submission UUID | Generated by the server (v4 UUID) when the form is rendered, carried in a signed form token so the server only accepts UUIDs it issued. Used for idempotency. |
| Reference number | Generated by the server on acceptance (section 14). |
| Submitted at | Server clock, stored in UTC (ISO 8601); shown to the applicant in IST (Asia/Kolkata). |
| Submitted IP | The connecting IP (`REMOTE_ADDR`). Forwarded headers such as `X-Forwarded-For` are ignored unless the request comes from a configured trusted proxy. `TODO(verify)`: whether seqfast.com is behind a CDN/proxy (for example Cloudflare); if so, the trusted-proxy list must be configured or every application records the proxy's IP. |
| Job snapshot | Job ID, title, category, and `bed_ctet` value at submission time. |
| Declaration snapshot | Version ID and exact text shown. |
| File metadata | Slot, random stored name, size, detected type, SHA-256, original filename. |
| Form version | Version of this specification the form implements. |

The user agent is not recorded. Anti-spam: a hidden honeypot field (a filled
honeypot gets a generic success-looking page and nothing is stored) and a
per-IP rate limit (proposed: 5 accepted submissions per IP per hour). CAPTCHA
is not proposed for this phase (**[Decide]** Q16).

Duplicate protection: if the same submission UUID arrives again (double
click, refresh, back-and-resubmit), no new outbox entry is created and the
applicant sees the original confirmation.

## 13. Look and feel, mobile, accessibility, and no-JavaScript behaviour

### 13.1 Matching the seqfast.com Divi theme

- The form is output by the plugin (for example through a shortcode placed in
  a Divi Text/Code module on the Apply page), so it sits inside the theme's
  normal header, footer, and content width. It does not use Divi Builder
  modules or Divi's own contact form, so it keeps working if the theme is
  changed or updated.
- The plugin ships one small stylesheet, loaded only on pages that contain the
  form, with every rule scoped under a wrapper class (for example
  `.sqf-apply`) so it cannot restyle the rest of the site. Fonts, body text
  colour, and link colour are inherited from the theme; buttons, input
  borders, focus colour, and error colour are set through a few CSS custom
  properties that are filled with the site's real values.
- **Observed on the live Careers page (2026-12-01, public HTML and theme
  stylesheet headers only):**

  | Item | Value |
  |---|---|
  | WordPress | 6.8.5 (`generator` meta tag) |
  | Theme | Divi 4.0.4 (`Version:` in `Divi/style.css`; the `?ver=6.8.5` on that stylesheet is the WordPress version, not Divi's) |
  | Child theme | Divi Child Theme 1.0.2 (`Template: Divi`) |
  | Other form plugin | Contact Form 7 6.0.6 |
  | Web server | Apache; no CDN/proxy headers or CDN asset hosts seen |
  | Heading font | Montserrat, weight 700, line-height 1.35em (Divi inline styles) |
  | Body / input font | Open Sans (applies to `body, input, textarea, select`) |
  | Text and heading colour | `#000000` |
  | Link / accent colour | `#e02b20` (link colour); `#e60a00` is the most-used red on the page |
  | Footer | `#000000` background |

- Form colour tokens (proposed): text `#000000`; primary button background
  `#e02b20` with white text (4.63:1); small text, focus outline, and error
  text `#c30800` (6.26:1 on white). Both brand reds only just pass 4.5:1, so
  the darker shade is used wherever text is small or meaning matters. Because
  the brand colour is red, errors are marked with an icon and a text label,
  never by red alone.
- `TODO(verify)`: still unknown from outside — the child theme's own CSS and
  templates (whether they affect form controls or buttons), Divi Theme
  Options button settings, and the PHP version and upload limits (checkpoint
  2). The local Docker site must run Divi 4.0.4 and the child theme, supplied
  from your Elegant Themes account and the live site; Divi cannot be
  downloaded from a public source.
- Note for the site owner (outside this project): Divi 4.0.4 dates from
  late 2019 and has had many updates, including security fixes, since then.
  The local site matches 4.0.4 so the form is tested against what applicants
  actually see.
- No CDN was detected, so `REMOTE_ADDR` is expected to be the applicant's IP
  (section 12). Confirm with the host that no reverse proxy sits in front of
  Apache.

### 13.2 Mobile phones

- Mobile-first, single-column layout; usable at 320 px width with no
  horizontal scrolling. Qualification and experience rows are stacked cards
  on phones, not wide tables; they become a grid only on wide screens.
- Touch targets at least 44 × 44 px; input text at least 16 px (prevents iOS
  zooming in on focus).
- Correct keyboards and autofill: `type="email"`, `type="tel"`,
  `inputmode="numeric"` for PIN and years, and `autocomplete` values (`name`,
  `email`, `tel-national`, `address-line1`, `address-line2`,
  `address-level2`, `address-level1`, `postal-code`, `bday`).
- File inputs allow choosing from files or the camera (`accept` limited to
  PDF/JPG/PNG); the drawn signature pad works with touch and is large enough
  to sign on a phone in portrait.
- Page weight kept small (no external fonts or libraries beyond what the theme
  already loads) for slow mobile connections.

### 13.3 Accessibility (target: WCAG 2.2 level AA)

- Every input has a visible `<label>`; placeholders are never used as labels.
  Required fields carry a red `*` (explained at the top: "Fields marked * are
  required"), plus hidden text "required" for screen readers and the HTML
  `required` attribute, so the meaning never rests on colour or the symbol
  alone. Optional fields have no mark. Conditionally required fields add a
  short note (for example "* for PGT/TGT posts") until the chosen post settles
  it. Row groups use `fieldset`/`legend`. Hint text (formats, limits) sits under the
  label and is linked with `aria-describedby`.
- Fully keyboard operable in a logical order; visible focus outline on every
  control (not removed by theme CSS); no keyboard traps, including in the
  signature pad, which also offers the upload alternative.
- Errors as in section 11: summary at the top that receives focus after a
  failed submit, each item a link to its field, inline message under the
  field, `aria-invalid` on the field. Errors are shown in text and an icon,
  not by red colour alone.
- Text contrast at least 4.5:1, input borders and focus outlines at least
  3:1. Layout still works at 200% zoom and with text spacing increased.
- Dynamic changes (B.Ed./CTET rows appearing, rows added/removed, experience
  total updated) are announced through a polite live region; focus moves to
  the first field of a newly added row.
- No time limit the applicant can hit while filling the form other than the
  form-token expiry, which must be long (proposed 24 hours) and fails safely
  with error X-ERR-EXPIRED while keeping typed values.
- Checked in checkpoint 4 with keyboard only, a screen reader (VoiceOver on
  iPhone and macOS), an automated checker, and a real phone.

### 13.4 Without JavaScript
- Without JavaScript: all sections are shown; B.Ed./CTET rows show "Only for
  teaching posts" and are validated by the server according to the selected
  job; fixed numbers of blank rows are rendered (5 additional qualifications,
  3 experience rows); a drawn signature falls back to an image upload.
- With JavaScript: B.Ed./CTET rows show/hide as the position changes; rows can
  be added/removed; experience totals are previewed; file size/type is
  pre-checked before upload.

## 14. Confirmation screen and reference number

**Reference number format (proposed):** `SQF-YYMMDD-XXXXXX`, for example
`SQF-261201-7K3M9Q`, where `YYMMDD` is the IST submission date and `XXXXXX` is
6 random characters from Crockford Base32 (digits and letters without I, L, O,
U). It is random rather than sequential, so it does not reveal application
volumes, and it is checked for uniqueness in the outbox. It is not a password:
it never gives access to the application.

Note: the existing ingest design (`docs/design.md`, `docs/ingest_api.md`) has
the **dashboard** generate the reference number on ingest. Because the
applicant must see a reference before delivery happens, this specification
moves generation to WordPress; the dashboard must store this reference instead
of creating its own. That contract change belongs to the delivery phase.

**Confirmation page** (reached by redirect after a successful POST, so a
refresh does not resubmit):

> **Application submitted**
>
> Thank you. We have received your application for **{job title}**.
>
> Your reference number is **SQF-261201-7K3M9Q**. Please keep it for any
> questions about your application.
>
> Submitted on 1 December 2026 at 14:32 IST.
>
> Our HR team will review your application. If you are shortlisted, we will
> contact you using the email address or mobile number you provided.
>
> Note down the reference number or take a screenshot now. This page can
> only be reopened for 30 minutes.

The page does not repeat the applicant's name, email, mobile, date of birth,
or documents. The confirmation URL carries an unguessable random token, not
the reference number or any personal data. Refreshing or reopening the page
shows the same confirmation for 30 minutes (changed 2026-12-01 from "shown
once", checkpoint 4 finding F3, so a refresh does not lose the reference);
after that it shows "This confirmation page has expired" and tells the
applicant to contact HR with their name and position.

Whether to also send a confirmation email containing only the reference
number is **[Decide]** Q17 (`docs/design.md` currently sends it only after
successful delivery to the dashboard).

## 15. Mapping to the existing ingest contract (for later)

This phase writes only to the outbox. For the record, the current
`ingest_security.py` validator would need changes before it could accept what
this form produces:

- No keys for reference number, submitted-at, job snapshot, document slot
  labels, talent-pool consent, CTC/notice period, or structured address.
- It requires `percentage_grade` and `board_institute_university` in every
  qualification row (this specification is compatible) and a full `from_date`
  `YYYY-MM-DD` for experience (this form collects month and year — the first
  of the month would be sent, **[Decide]** Q15).
- Its passing-year minimum is 1900; this form uses 1950 (compatible).

These are listed so they are not forgotten; nothing in this phase depends on
the backend choice.

## 16. Open questions for HR

1. **Positions list.** Confirm the full list of open positions and the
   category of each (academic / sports / operations / technology). Should
   there be a "General application" option?
2. **Declaration wording.** Approve or edit the draft in section 10. Does it
   need a Hindi version?
3. **Signature.** Drawn on screen (finger/mouse, saved as PNG), uploaded image
   of a signature on paper, or allow both? Recommendation: allow both, with
   drawing as the default and upload as the fallback.
4. **Required documents per role.** Confirm the slots and which are required
   for academic, sports, operations, and technology posts. Is a photograph
   still needed? Should CVs in Word format (`.doc`/`.docx`) be accepted? (The
   ingest contract accepts PDF/JPG/PNG only.)
5. **CTC and notice period.** Keep current CTC, expected CTC, and notice
   period (section 8) or drop them?
6. **Privacy notice and talent pool.** Approve the privacy notice text,
   retention periods, and the optional talent-pool consent checkbox.
7. **Age limits.** The Careers page sets per-post limits for most sports posts; the form now applies them (2026-12-01). Is age counted on the application date or a fixed cut-off date? Should academic, operations and technology posts have limits other than 18–70?
8. **Mobile numbers.** Indian mobiles only, or allow international numbers?
   Is an alternate number wanted?
9. **Address.** Structured (line, city, state, PIN) as proposed, or one text
   box? Should a separate permanent address be collected?
10. **Uploads on error.** Accept that applicants must re-select files after a
    validation error (simpler, safer), or keep already-validated files on the
    server for up to 2 hours so they don't have to (more convenient, more
    stored data)? Are 10 files / 20 MB total enough?
11. **Results awaited.** Should applicants whose final results are pending
    (passing year = next year) be allowed to apply?
12. **Required qualifications.** Is Class XII required for every post? Is
    Graduation required for academic posts only? Is Post graduation required
    for PGT posts?
13. **B.Ed./CTET scope.** Confirm the proposed `bed_ctet` defaults: required
    for PGT/TGT, optional for Yoga Teacher, Wardens, Lab Assistant, and
    Project Lead, hidden for all others. Should state TETs count instead of
    CTET?
14. **Designation vs post held.** What is the difference HR wants? (One
    reading: designation = job title, post held = subject/grade or level, for
    example "TGT — Mathematics".) If they are the same, one field can go.
15. **Experience dates.** Is month + year precise enough? Should overlapping
    jobs be merged when calculating total experience?
16. **Spam protection.** Is honeypot + rate limiting enough to start, or is a
    CAPTCHA wanted from day one?
17. **Confirmation email.** Send a reference-only confirmation email at
    submission time, or only after delivery to the dashboard?
18. **Divi theme access.** The live site runs Divi 4.0.4 with Divi Child
    Theme 1.0.2. Can you supply both (Divi from your Elegant Themes account,
    the child theme from the live site) for the local Docker site? Without
    them the local form can only be styled against a stand-in theme.
