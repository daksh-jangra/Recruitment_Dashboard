# Checkpoint 4 — Test report: fake applicants

**Date:** 2026-12-01
**Tested:** `wp-plugin/sqf-application-form` 0.1.0 at merge commit `7ac5a9e`
**Where:** local Docker site only (`http://localhost:8080/?page_id=5`). The live
site was not touched. Every applicant, address, phone number and document is
fake.
**Status:** Tested, then fixes applied on 2026-12-01 (plugin 0.2.0): F1–F4,
F6 and the F12 decision (CTC in LPA). F5 was withdrawn — it was caused by the
test script, not the form (see 5.1). Polish items F7–F11 and F13 fixed in
plugin 0.2.1 (section 9). No findings are open.

## 1. Summary

| Area | Result |
| --- | --- |
| Automated unit and security tests | 166 / 166 pass (180 / 180 after fixes) |
| Automated HTTP security tests | 90 / 90 pass (98 / 98 after fixes) |
| Container log free of applicant data | Pass |
| Fake applicants, one per job category | 4 / 4 accepted after fixing mistakes, plus Yoga Teacher after the fixes |
| Deliberate mistakes caught with a clear message | 11 / 11 server-side, plus PIN and file size |
| Phone layout (375 px) | Pass — no sideways scrolling, 16 px text in fields |
| Keyboard-only use | Pass |
| Labels and ARIA wiring (149 controls) | Pass |
| Outbox storage and permissions | Pass |
| PII in debug log | None found |

**Verdict:** the form works and is safe to keep building on. Nothing found
breaks security or loses an application. Five usability and accessibility
issues were found and **fixed** (section 5.1); a sixth (F5) was a test
mistake and is withdrawn. The six polish items were fixed too (section 5.2).

## 2. How the tests were run

1. `sh wp-plugin/tests/run.sh` — the automated suites from checkpoint 3.
2. A real browser (Chromium, in the Claude desktop app's browser pane) on the
   local site. Text fields and file selections were filled by a small script;
   **signatures were drawn with real mouse drags** and **submit, error links,
   Tab, Enter and expanding sections used real clicks and key presses**.
3. Phone checks used a 375 × 812 viewport with a mobile user agent (iPhone-size
   screen). This is an emulation, not a physical phone (see section 7).
4. Stored submissions and the debug log were inspected inside the container.

To repeat step 1:

```bash
sh wp-plugin/tests/run.sh
```

Step 2 is manual; the scenarios are listed in section 3 so anyone can repeat
them.

### Environment note

After switching git branches, the WordPress container showed an empty plugin
folder ("plugin could not be found"). Docker Desktop keeps pointing at the
folder that existed before the switch. Fix:

```bash
cd local-wp && docker compose up -d --force-recreate --wait wordpress
```

The database and outbox are kept. Worth adding to `local-wp/README.md`.

## 3. Fake applicants

| # | Device | Post (category) | Path through the form | First try | Result |
| --- | --- | --- | --- | --- | --- |
| 1 | Desktop | PGT Physics (academic, B.Ed./CTET required) | Class X → PG, B.Ed., CTET, 1 current job, 6 documents, drawn signature | Rejected: subjects missing for Graduation, PG, B.Ed. (see F1) | Accepted — `SQF-261201-CH0CCV`, 7 files |
| 2 | Desktop | Football Coach (sports) | Additional qualification (coaching licence), 2 jobs, talent-pool consent, wrote CTC as "6 LPA" | Rejected: current CTC missing (see F2), "6 LPA" not a number | Accepted — `SQF-261201-W2RMRE`, 4 files |
| 3 | Phone | Operations Executive (operations) | Fresher, PG, signature **uploaded as an image** | — | Accepted first time — `SQF-261201-CXMSHF`, 3 files |
| 4 | Phone | Software Engineer (technology) | Name with apostrophe and hyphen, 2 jobs, signature **drawn on phone** | — | Accepted first time — `SQF-261201-CCFWJH`, 3 files |

Also checked while switching jobs:

- Sports, operations and technology posts hide B.Ed./CTET and their documents,
  and disable the hidden fields so they are not sent.
- TGT/PGT show B.Ed. and CTET as **(required)**; Yoga Teacher and Hostel
  Warden show them as **(optional)**, matching the sample job settings.
- Class X/XII mark sheets switch between required (academic) and optional
  (others).
- Experience totals are right: Aug 2020–Jan 2023 = 2 years 6 months;
  Feb 2023–now = 3 years 11 months; overall 6 years 5 months.
- Refreshing the confirmation page does not resubmit (Post/Redirect/Get works).

## 4. Mistakes applicants make

### 4.1 Empty form

Clicking Submit on an empty form gave **19 errors** in a summary at the top.
The summary received keyboard focus, is announced as an alert, every item
links to a field that exists and is visible, and the typed values that were
entered are kept. The form turns off the browser's own pop-ups
(`novalidate`), so every error uses this summary.

### 4.2 Many mistakes at once (TGT Mathematics)

| Mistake | Message shown |
| --- | --- |
| Date of birth in 2011 | You must be between 18 and 70 years old to apply. |
| 9-digit mobile | Enter a 10-digit Indian mobile number, for example 98765 43210. |
| Typo in "confirm email" | The email addresses do not match. |
| Grade "150%" | Enter a percentage (0–100), a CGPA such as 8.2/10, or a grade. |
| Class XII year before Class X | The passing year for Class XII / Diploma must be later than Class X. |
| Job end date before start date | Experience 1: the end date must be after the start date and not in the future. |
| Word file (.docx) as CV | CV / résumé must be a PDF file. |
| PDF renamed to `photo.jpg` | Recent photograph must be a JPG or PNG file. |
| Password-protected PDF | B.Ed. / CTET certificates is password-protected. Upload a version without a password. |
| Typed name "Asha T" | Type your full name exactly as entered above. |
| No signature | Add your signature. |
| 5-digit PIN | Enter a 6-digit PIN code. (Checked again by real click after F5 was withdrawn.) |
| 6 MB scan | Removed straight away in the browser: "This file is larger than 5 MB. Choose a smaller file." (announced to screen readers) |

After an error, typed answers are kept; files and the signature must be added
again (as stated in the error summary and decided in the spec).

## 5. Findings

### 5.1 Fix before go-live — done

All rows below except F5 were fixed in plugin 0.2.0 and rechecked in the
browser with real clicks (section 8).

| ID | Problem | Who it affects | Fix |
| --- | --- | --- | --- |
| F1 | "Subjects" is required for Class XII, Graduation, PG, B.Ed. and CTET, but the form never says so: the field has no "(required)" marker and the section hint lists board, year and grade only. Only Class X says "Subjects (optional)". Applicant 1 hit this. | Everyone | **Fixed.** The section instructions now say: fill in every box, including the main subjects; only Subjects for Class X may be left empty. (A per-field "(required)" was not used because Graduation and PG are required only for some posts, and a marker there would be wrong for the others.) |
| F2 | "Current CTC" is labelled **(optional)** with the hint "Required if you are currently working", even after "I currently work here" is ticked. Applicant 2 hit this. | Anyone employed | **Fixed.** Current CTC and Notice period switch between "(optional)" and "(required)" as "I currently work here" or "I am a fresher" is ticked; the page re-shown after an error starts in the right state. |
| F3 | The reference number is shown once. Refreshing or reopening the confirmation page shows "check the confirmation page you saw after submitting", and no email is sent in this phase, so the reference is lost. | Anyone who refreshes | **Fixed.** The confirmation can be reopened for 30 minutes (it shows only job, reference and time) and asks the applicant to note the reference or take a screenshot. After 30 minutes it says the page has expired and to contact HR. |
| F4 | Clicking an error in the summary moves the cursor to the field, but the page scrolls so the field's **label and red error message are just above the screen**. | Sighted users, especially on phones | **Fixed.** The error links now scroll the whole field (label, hint, message, input) into view with space above, then place the cursor in the input. |
| F5 | ~~Two error styles: browser pop-ups and the server summary.~~ | — | **Withdrawn — not a real problem.** The form already has `novalidate`. A line in the test script (`noValidate = false`) switched it off, and a `checkValidity()` call was misread as the browser blocking. A real click on Submit goes straight to the server summary. |
| F6 | Section titles (Position, Personal details, Address, …) look like headings but are not marked as headings. Screen-reader users jumping by heading find only 2 on the page. | Screen-reader users | **Fixed.** Each section title is now an `<h2>` inside its `<legend>`, styled to look the same; screen readers find 9 headings. |

### 5.2 Polish — done in 0.2.1

| ID | Problem | Fix |
| --- | --- | --- |
| F7 | An **empty** name or date of birth gets a format message ("Enter your full name using letters, spaces…"). | **Fixed.** Empty fields now get "Enter your full name." / "Enter your date of birth."; a wrongly typed name still explains the allowed characters. |
| F8 | "Enter the subjects for B.Ed.." (double full stop); "certificates **is** password-protected". | **Fixed.** Double full stops are removed wherever a label ends in "."; upload messages now read "The file for B.Ed. / CTET certificates is password-protected…". |
| F9 | The reference number wraps at its hyphen on phones (`SQF-261201-` / `CXMSHF`). | **Fixed.** The reference never breaks across lines. |
| F10 | The browser tab title stays "Apply – …" on the error and confirmation pages. | **Fixed.** Titles start with "Error: ", "Application submitted – " or "Confirmation expired – ". TODO(verify) with Divi's title handling. |
| F11 | Ticking "I am a fresher" leaves the experience rows open (the server rejects fresher + experience with a clear message). | **Fixed.** Ticking hides and disables the experience rows; unticking brings them back with what was typed. Without the script, the server check still applies. |
| F12 | CTC written as "6 LPA" is rejected (message is clear). | **Decided 2026-12-01:** ask in LPA with a numeric value (for example 6 or 6.5). **Done in 0.2.0:** the form asks in LPA and stores a number; "6 LPA" now gets "Enter your expected CTC as a number in lakhs per year, for example 6.5. Do not type LPA, lakh or ₹." |
| F13 | The signature pad on a 375 px phone is 281 × 94 px. Usable, but small. | **Fixed.** On screens under 600 px the box is 2:1 (277 × 137 px on a 375 px phone) and the drawing surface is resized to match, so the stored signature is not squashed. |

### 5.3 Checked and fine

- Honeypot is hidden from sight, keyboard and screen readers.
- Focus ring: 3 px, colour `#c30800`, visible on every control.
- Tab order follows the page; no positive `tabindex`.
- The drawing pad is skipped by Tab; keyboard users reach "Upload an image
  instead", and Enter takes them straight to the file picker.
- "Add more qualifications" and "Add more jobs" open with Enter.
- Autofill hints on name, date of birth, phone, email and address.
- Phone: no sideways scroll; text fields use 16 px text (no iPhone
  zoom-on-tap); checkboxes are 24 × 24 px (WCAG 2.2 minimum) with clickable
  labels; numeric keypad for PIN, years and CTC.

## 6. Outbox and logs

- 9 submissions stored (4 from this report, 5 from the automated suite).
  Each has `submission.json`, `meta.json` and `files/`.
- Folders `700`, files `600`, owned by the web server user. Stored file names
  are random; original names are kept only inside `submission.json`.
- `tmp/` is empty: rejected attempts left no files behind.
- No copy of any applicant file or data under the web root.
- `submission.json` contains every field the brief asked for (job, personal
  details, six qualification rows with subjects, experience with totals,
  declaration text/version/acceptance/typed name, signature, documents,
  submission time and IP) and **no Aadhaar field**.
- The debug log has 28 lines, all whitelisted keys (event, code, uuid,
  reference, job, file count, error field ids). A search for every fake name,
  email, phone, PIN and street gave **0 hits**.
- IP recorded locally is `172.20.0.1` (Docker's gateway). On live, with no
  proxy in front, it will be the visitor's real address.

## 7. Not covered — please verify

1. **Real phones.** Only an emulated 375 px Chromium screen was used. Try one
   Android phone (Chrome) and one iPhone (Safari), including drawing the
   signature with a finger.
2. **iPhone photos (HEIC).** The photo slot asks for JPG/PNG; iPhones usually
   convert HEIC to JPEG on upload in that case. TODO(verify) on a real iPhone.
3. **Real screen readers.** Labels and ARIA were checked in code, not with
   NVDA, TalkBack or VoiceOver. A 10-minute pass with one of them is advised.
4. **Divi look.** Divi files are not in `local-wp/themes/`, so all visual
   checks ran on the default theme. Recheck once Divi 4.0.4 and the child
   theme are added.
5. **Real scans.** Test files were small and generated. Try a real phone
   scan close to 5 MB and a real password-protected PDF (the detection is a
   heuristic).
6. **Live server limits.** Live `post_max_size` is 12M; the form allows 20 MB
   in total. The server admin must raise it to 25M before go-live (already a
   no-go gate in `docs/go_no_go.md`).

## 8. Fixes applied (plugin 0.2.0)

| Change | Files |
| --- | --- |
| CTC asked in LPA: number only, 0–1000, up to 2 decimals; decimal keypad on phones; stored as `current_ctc_lpa` / `expected_ctc_lpa` (numbers) | validator, config, form, spec section 8 |
| F1 subjects instruction | form |
| F2 "required if working" marker | form, script |
| F3 confirmation reopens for 30 minutes | form, spec section 14 |
| F4 error links keep label and message in view | script, styles |
| F6 section headings | form, styles |
| Version 0.1.0 → 0.2.0 so browsers load the new script and styles | plugin file |
| Tests: +14 unit (LPA formats), +8 HTTP (headings, LPA, markers, refresh keeps reference) | tests |

**Rechecked after the fixes**

- `sh wp-plugin/tests/run.sh`: 180 / 180 unit, 98 / 98 HTTP, container log
  clean.
- Browser, real clicks: Current CTC / Notice period markers switch on ticking
  and unticking; 9 headings found, same look; new Yoga Teacher applicant with
  CTC 3.6 / 4.2 LPA and a 9-digit mobile → one error; clicking it showed the
  label, hint, message and input together; after fixing, accepted as
  `SQF-261201-RZ0S8T`; refreshing the page showed the same reference; stored
  as `"current_ctc_lpa": 3.6, "expected_ctc_lpa": 4.2`; no duplicate.

**Note for the dashboard phase:** the outbox fields changed from rupees
(`current_ctc`, `expected_ctc`) to LPA (`current_ctc_lpa`,
`expected_ctc_lpa`). Old local test submissions were cleared by the test
run; nothing real is affected.

## 9. Polish fixes (plugin 0.2.1)

| Change | Files |
| --- | --- |
| F7 plain messages for empty name and date of birth | validator |
| F8 no double full stop; upload messages start "The file for …" | validator, uploads |
| F9 reference on one line | styles |
| F10 outcome in the page title (`document_title_parts` filter, present in WordPress 6.8.5 core) | form |
| F11 experience rows hidden for freshers | script |
| F13 taller signature box on phones, canvas pixels matched | styles, script |
| Version 0.2.0 → 0.2.1 | plugin file |
| Tests: +4 unit (messages), +4 HTTP (page titles, expired link) | tests |

**Rechecked:** `sh wp-plugin/tests/run.sh` — 184 / 184 unit, 102 / 102 HTTP,
container log clean. In the browser at 375 px: fresher hides and restores
the experience rows; a new Swimming Coach fresher signed by drag on the
taller box and was accepted as `SQF-261201-Z9J6JJ`; stored with no
experience rows, `expected_ctc_lpa` 3.25 and a 600 × 297 signature; the
title read "Application submitted – …" and the reference stayed on one line.
On desktop the signature box is unchanged (3:1).
