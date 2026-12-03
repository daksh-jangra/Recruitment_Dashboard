# Phase 3, checkpoint 4: Documents, virus scan and application record

Date: 2026-12-03 (started 2026-12-02). Branch: `phase3-checkpoint4` (from `phase3-checkpoint3`,
PR #10). Nothing in this checkpoint is committed yet. Local only, fake data
only. Nothing was deployed.

## Summary

| Goal | Result |
|---|---|
| Every uploaded file is virus-scanned before anyone can open it | **Yes.** ClamAV 1.5.5 in its own container; files show "Scanning…" until clean |
| Infected files are held apart and can never be opened | **Yes.** Moved to a separate quarantine folder and recorded (tested with the EICAR test file) |
| Hidden photo details (camera, location) removed | **Yes.** From JPEG and PNG files after a clean scan. PDFs are not changed |
| Document viewer matching the mockup | **Yes.** List by slot, preview, file details, download |
| Every view and download recorded; limit per person | **Yes.** 100 per person per 10 minutes |
| Application record PDF with masked details and a fingerprint | **Yes.** Created after the scan, stored privately, SHA-256 checked every time it is opened |
| New record version (HR Admin only), old versions never changed | **Yes** |
| Tests through the API | **Yes.** 154 new checks, all passing |

## Who can open what (enforced by the server)

| | HR Admin | HR Manager | Auditor | Interviewer |
|---|---|---|---|---|
| Uploaded documents | Yes | Yes | No (sees only the list of names) | No (checkpoint 5: own candidates) |
| Application record (masked) | Yes | Yes | Yes | No |
| Create a new record version | Yes | No | No | No |

## Screenshots

In `design/screenshots/cp4/`:

| File | Shows |
|---|---|
| `01-hr-admin-applicant-documents.png` | Applicant page, HR Admin: documents with scan state (mark sheet "Held by virus scan"), the two record versions, "Create new version", "View signature", and every view in the history |
| `02-hr-admin-viewer-cv.png` | Viewer with the CV in the browser's PDF viewer, file details, held file greyed out |
| `03-hr-manager-viewer-photo.png` | Viewer with the photo; "Photo details (location, camera): Removed" |
| `04-hr-admin-viewer-record.png` | The application record v1: masked personal details, fingerprint |
| `05-auditor-viewer-record-only.png` | Auditor: only "Records" in the list, no documents |
| `06-auditor-applicant-documents.png` | Auditor's applicant page: documents listed but not openable, no "Create new version" |
| `08-hr-manager-viewer-phone.png` | Viewer on a phone (signature) |

In shots 02 and 05 the PDF page looks blank: the screenshot tool's
background browser takes the picture before Chrome's PDF viewer has drawn
the page. Shot 04 shows the same viewer once it has drawn. The files are
correct (the tests check every byte).

## What was built

1. **Virus scanner.** A ClamAV container (pinned by digest) on the internal
   network, with outgoing access only for its own signature updates.
   - When the website sends an application, a background job scans its files
     after the application is saved, so the website never waits for the scan.
   - A scheduled job every 5 minutes catches anything missed (for example
     while the scanner was restarting). If the scanner is down, files simply
     stay at "Scanning…" and cannot be opened.
   - Files the same applicant uploaded twice (for example the same PDF for mark
     sheets and degree) are stored once and scanned once.
2. **Quarantine.** An infected file is moved out of the files folder into a
   private `quarantine` folder (named by its fingerprint, not the applicant's
   name), marked "Held by virus scan", and recorded in the history with
   ClamAV's finding.
3. **Photo details removed.** After a clean scan, JPEG and PNG files are
   re-saved without camera, location or hidden text. The picture keeps its
   correct rotation. PDFs are left exactly as uploaded.
4. **Document viewer** at `/hiring/applications/<reference>/documents`.
   - PDFs open in the browser's own PDF viewer; images are shown as images.
   - Downloads are named by reference and slot, for example
     `SQF-261202-DT0001-cv.pdf`. The applicant's own file name is never used.
   - Each file reply carries protective headers: the browser must treat it
     as PDF/JPEG/PNG (never as a web page), nothing inside it may load or
     run anything, only our own pages may show it in a frame, and it is not
     cached.
   - Frappe's own `/private/files/...` addresses stay closed to HR accounts.
5. **Applicant page.** Documents now show their scan state and open in the
   viewer (HR Admin and Manager). The signature has a "View signature" link.
   The application record and its versions are listed, with "Create new
   version" for HR Admin. The history shows views, downloads and records.
6. **Application record PDF** (A4, template `record-v1`).
   - Created automatically once every file has been scanned.
   - Personal details are masked: date of birth, mobile (last 2 digits only),
     father's/husband's name and address. No salary, because the Auditor can
     open it.
   - The signature image is included only if it passed the scan.
   - Stored privately with its SHA-256 fingerprint. Every time it is opened,
     the file is checked against the fingerprint; a changed file is refused.
   - "Create new version" makes v2, v3 … ; earlier versions are never changed.
7. **Existing files.** All 295 applications from the form were scanned and
   given a record v1: 801 files, all clean, none held.

## Memory used by ClamAV

| Moment | Memory |
|---|---|
| Normal (signatures loaded, scanning) | about 1.0 GB |
| During a signature reload (it briefly holds two copies) | peak about 1.9 GB |

A server needs about 2 GB free for ClamAV on top of everything else. Signature
reloads happen after the regular signature updates.

## Test results

All passing.

| Suite | Result |
|---|---|
| **New:** documents, scan and record (`local-frappe/tests/test_hiring_documents.py`) | 154 passed |
| HR screen sign-in and blocking | 178 passed |
| Applications list and applicant page | 134 passed |
| Dashboard unit tests (8 new) | 90 passed |
| Dashboard ingest test (updated, see below) | 77 passed |
| Local dashboard checks (4 new ClamAV checks) | 45 passed |
| Form plugin tests | 38 passed |
| Local WordPress checks | 20 passed |
| Website → dashboard end-to-end (updated, see below) | 54 passed |

Two older tests were updated, because this checkpoint changes what they saw:
- The ingest test now ignores the record PDF, which is a new file attached to
  each applicant. Its "no files left behind" count also leaves out record PDFs,
  which the background job writes for other applications while the test runs.
- The end-to-end test still checks every file byte for byte, except photos
  the scan job re-saved without their hidden details. Those differ on purpose.

Also confirmed: when saving an application fails and is rolled back, no scan
job is queued for it (Frappe drops jobs waiting for a save that never happens).

### What the new test checks

- A fake applicant is created with a clean PDF CV (also used for the degree
  slot), a JPEG photo with fake camera and location details, a PNG signature
  with hidden text, and a mark sheet containing the EICAR test file. The
  background job is queued exactly as the website's ingest does, and the real
  worker and ClamAV process it.
- EICAR is held: quarantined, moved out of the files folder, kept in the
  quarantine folder, recorded, and refused to everyone.
- Photo and signature metadata are gone; the PDF is unchanged.
- HR Admin and Manager can open and download clean files, with the right
  type, reference-based names and all protective headers; each view and
  download is recorded. Empty slots, made-up slots, unknown references and
  Frappe's `/private/files` address are refused.
- Record v1: exists, its SHA-256 matches, and its text contains the
  reference but no mobile, relative's name, address, PIN code or salary.
- HR Admin, Manager and Auditor can open the record; bad version numbers
  give "not found".
- The Auditor gets no documents at all, only the record.
- Only HR Admin can create a new version (with the anti-forgery token, not by
  a plain link); v1 stays byte-for-byte the same; a record changed on disk is
  refused.
- A file still waiting for the scan is refused, and a new version cannot be
  made while a scan is waiting.
- The 101st file in 10 minutes is refused (records included).
- The Interviewer, a user with no HR role and signed-out visitors are refused
  everything.

### How to run it

```sh
python3 local-frappe/tests/test_hiring_documents.py
```

## Assumptions and decisions to check

1. **The Auditor sees the list of documents** (names, sizes, scan state) on
   the applicant page, as in checkpoint 3, but can open none of them. Only the
   masked record opens.
2. **Every clean photo is re-saved once**, even if it had no hidden details
   (JPEG at quality 92). The picture looks the same, but its fingerprint
   changes. PDFs are never changed, so details stored inside a PDF (for example
   the author's name) stay. Removing those would mean rewriting PDFs, which can
   damage them.
3. **A photo that cannot be read as an image** stays as it is. It is marked
   clean if the scan passed, and shows "Photo details: Not removed".
4. **Frappe itself refuses a "PDF" that is not a real PDF** at upload, so
   broken files never reach the scan. (For the EICAR test, the test-virus bytes
   were swapped in on disk.)
5. **If the scanner is down**, files stay at "Scanning…" and are retried every
   5 minutes, with no limit and no alert yet. Alerts can come with the audit
   log (checkpoint 7).
6. **A file missing from disk** is treated as held ("File missing") and never
   shown.
7. **Held files are kept in the quarantine folder indefinitely.** Please
   decide how long to keep them (for example 30 days, then delete).
8. **The fingerprint proves a record has not changed since it was made**, as
   long as the database itself is not changed. It is not a digital signature:
   someone who can change both the database and the file could replace a
   record. Signing records would be a separate step.
9. **A new record version is made only on request** (HR Admin). Changing an
   applicant's details later does not create one automatically. No reason is
   asked for when creating a version.
10. **Views and downloads are recorded with user, time and document**, but not
    the IP address. Reveals record the IP address. Should document views
    record it too?
11. **One limit covers documents and records together:** 100 per person per
    10 minutes.
12. **The protective headers were checked in Chrome** (the PDF viewer still
    works inside the page). Safari and Firefox have not been checked.
    TODO(verify).
13. **ClamAV needs about 2 GB of memory at its peak** and outgoing internet
    access for signature updates (its own small network; nothing else uses it).
14. **Frappe stores identical files once, even across applicants.** A shared
    file is scanned once, and the result applies to every slot that uses it.
15. **The test applicant `docs.test@example.test` is kept** (fake) so the
    screens can show a held file. It is recreated on every test run. Taking
    screenshots also adds "Document opened" entries to its history, because
    every view is recorded.
16. **App version is now 0.3.4.** It went up twice for stylesheet fixes, so
    browsers load the new styles.
17. **Not in this checkpoint**, as agreed: the Interviewer's documents (CV and
    certificates for their own candidates, checkpoint 5) and stage buttons
    (checkpoint 5).
