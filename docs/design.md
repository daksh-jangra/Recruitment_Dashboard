# HR application-review system design

**Status: Draft — awaiting user review and approval. No implementation is
authorized until this document is approved.**

## Goals and boundaries

- Build and test locally first; deploy to the separate server only after the
  local flow and production gates pass.
- Run the local development stack through Docker Compose. Keep configuration
  in environment variables, avoid absolute host-specific paths, and keep local
  secrets in a gitignored `.env` file.
- Use Frappe HR/ERPNext/HRMS as the primary dashboard if the feasibility and
  security checks below pass. Evaluate FastAPI only if a documented backend-fit
  failure meets the switch criteria in `docs/go_no_go.md`.
- The existing WordPress Careers page remains the applicant-facing entry
  point. The WordPress sender submits data and documents server-to-server; HR
  reviews applications in the dashboard.
- Use fake data only during development and testing. Aadhaar is omitted
  entirely.

## Proposed local topology

```text
Applicant browser
       |
       v
WordPress + existing form plugin + local sender plugin
       |
       | private Compose network; HMAC-authenticated request
       v
Frappe API / custom Frappe app
       |             |
       v             v
MariaDB           Redis + workers
       |
       v
Private document storage and versioned record PDFs
```

Compose services, their health checks, ports, and the supported Frappe Docker
deployment pattern must be selected for the pinned Frappe release before any
Compose files are written. Do not assume that a development image or
configuration works for production. Local-only ports should be bound to
loopback; MariaDB, Redis, and internal application ports must not be published
to the host or the internet. Use named volumes for persistent container data,
not absolute paths tied to one developer's machine.

The local WordPress container must include the same form plugin used by the
Careers page, or a clearly identified local substitute. Its sender and the
Frappe API must share a private Compose network. Production integration will
use HTTPS to the confirmed dashboard domain.

## Configuration and secrets

- Compose configuration is supplied through environment variables. `.env`
  contains local-only values and secrets and is gitignored; test values must be
  fake. Never commit `.env` or put secrets in source code.
- `TODO(verify):` Compose reads `.env` for interpolation, but this does not
  prove Frappe itself reads arbitrary environment variables. Verify the
  release-supported way to pass each required setting before implementation.
  Do not invent a Frappe configuration API.
- The requirement that secrets never be stored in a database must be checked
  against Frappe's actual handling of site credentials, API credentials, and
  encryption keys for the selected version. If the requirement cannot be met
  without unsupported changes, stop and present the conflict for a decision;
  do not silently store secrets in applicant records or claim `.env` alone
  solves it.
- WordPress production secrets must use the approved `wp-config.php`
  constants. Local secrets remain in `.env`; no secrets are copied between
  development and production.

## Applicant record

The Frappe app will extend the Job Applicant record, subject to confirming
compatibility with the selected HRMS release. The record includes:

- Candidate name, date of birth, father's/husband's name, mobile, email, and
  address.
- Qualifications child rows for Class X, Class XII, Graduation, Post
  Graduation, B.Ed., CTET, and additional qualifications. Each row has
  qualification, board/institute/university, passing year, percentage/grade,
  and subjects.
- Experience child rows with designation, organization, post held, from, to,
  and total experience.
- Declaration text/version, accepted flag, typed candidate name, signature
  image, submitted timestamp, and submitted IP.
- Unique submission UUID, generated reference number, and source Job Opening
  link.
- No Aadhaar field, value, upload, or test fixture.

The exact field names, types, validation limits, child-table definitions,
fixtures, and patches are implementation details for the approved data-model
step.

## Submission and ingest

The WordPress sender validates the form, stores retryable submissions and files
in a non-public outbox, then sends a multipart request to the Frappe ingest
endpoint over the private local Compose network. The production sender targets
the confirmed HTTPS dashboard domain.

The API will:

- Authenticate a dedicated, least-privilege API user and verify an HMAC-SHA256
  signature over the timestamp and exact request body; reject signatures older
  than five minutes using a constant-time comparison.
- Enforce idempotency using the submission UUID and return the existing
  application identity for a duplicate.
- Allowlist fields, file types, status values, and formats; reject unknown
  fields and invalid lengths or ranges.
- Enforce a 5 MB maximum per file, validate actual MIME/content, generate
  random storage names, and keep documents private.
- Apply per-IP rate limits and avoid applicant PII in application, web-server,
  and integration logs.

`TODO(verify):` The HMAC input for multipart requests must be specified against
the exact raw bytes received, including multipart boundaries, before coding.
Choose a stable sender serialization and confirm how the selected Frappe
request stack exposes the raw body; do not sign a re-encoded parsed form.
`TODO(verify):` Identify the actual WordPress form plugin and verify its
supported submit/hook API before writing an adapter. No plugin API is assumed.

## Review, privacy, and documents

- Roles: HR Admin, HR Manager, HR Reviewer, Interviewer, and Auditor. Only HR
  Admin and HR Manager may see sensitive fields. Interviewers receive limited
  fields; Auditor is read-only.
- Protect date of birth and mobile; omit Aadhaar. Exclude sensitive fields from
  list views, reports, exports, emails, and logs. A Reveal action, if needed,
  must record user, time, applicant, and IP.
- Store applicant documents privately and serve them only to authorized,
  authenticated users. Scan asynchronously with ClamAV, quarantine failures,
  strip image EXIF, and log document views/downloads without exposing PII in
  logs.
- Generate an A4 application-record PDF after successful ingest. Include
  qualifications, experience, declaration, typed name, signature, timestamp,
  reference number, and masked sensitive values. Store it privately with a
  SHA-256 hash and template version. Regeneration creates a new version and
  preserves the original.
- `TODO(verify):` Confirm version-specific Frappe behavior for field
  permissions, private-file authorization, document generation, attachment
  handling, status-change history, and secret storage before relying on it.

## Workflow and notifications

The target statuses are received, under review, shortlisted, interview
scheduled, interviewed, offered, accepted, rejected, and withdrawn. A Frappe
Workflow will enforce role-appropriate transitions and require a rejection
reason. Interview scheduling includes interview round/type, date/time,
interviewer, reminders, and an invitation with an `.ics` attachment.

Email templates may confirm receipt, shortlist, interview, rejection, and offer
using only the reference number and other non-sensitive information. Do not
include applicant details or documents in email. Add saved filters for posting,
status, CTET, B.Ed., experience range, and date. Prevent duplicates for the
same email and posting, while preserving the explicit submission UUID
idempotency behavior.

`TODO(verify):` Confirm the selected HRMS release's recruitment doctypes and
workflow capabilities; do not assume that Job Applicant supports every
requested field or transition without a tested prototype.

## Reliability, retention, and audit

- The WordPress outbox retries transient failures with bounded exponential
  backoff, caps attempts, and supports a wp-admin resend action. Prefer real
  server cron; fallback next-page-load processing must be bounded and must not
  lose or duplicate submissions.
- On success, delete the local outbox copy and files, then send the applicant a
  confirmation containing only the reference number.
- Configure daily encrypted database and private-file backups to a verified
  off-server destination, retain backups for 30 days, alert on failures, and
  test restoration to staging.
- Purge rejected applications after 12 months unless an explicit talent-pool
  consent applies. Purge application data after employee creation according to
  the approved policy. Log purge actions without PII and provide a per-applicant
  deletion-request procedure.
- Keep status-change, document-access, and sensitive-field reveal events
  auditable. `TODO(verify):` confirm whether selected-version Frappe history
  captures required status changes; otherwise design explicit audit records.

## Acceptance sequence

1. Start the local Compose stack using fake configuration and fake data.
2. Submit the local WordPress form and verify a single application is created.
3. Retry the same submission and verify idempotency.
4. Verify allowed and denied roles, private document access, and sensitive-field
   redaction.
5. Walk a fake applicant through every status and schedule an interview.
6. Download the private PDF, verify its hash/template metadata, regenerate it,
   and confirm the original remains unchanged.
7. Simulate dashboard downtime, retry delivery, and verify no lost or duplicate
   applications.
8. Run the required security tests and the manual role/UAT checklist before
   production planning.

## Production boundary and open decisions

Step 1's production install and go/no-go documents remain separate from the
local Compose setup. Production deployment is not approved: server OS/RAM,
domain, WordPress plugin/PHP version, Frappe release, and backup destination
remain unknown. Do not start a production install or process real applicant
data.

Before implementation approval, confirm:

1. The Frappe/ERPNext/HRMS release combination and official local Docker
   deployment method.
2. Whether the all-environment-variable and no-secrets-in-database requirements
   are supported by that release without unsupported modifications.
3. The actual WordPress form plugin and its verified submit hook.
4. The multipart HMAC byte format and per-context upload limits.
5. The authorized signature-image format, declaration text/version, and
   submitted-IP retention policy.
6. The talent-pool consent behavior and retention rules for withdrawn,
   accepted, and employee-created applications.
7. The off-server backup destination and production ownership/operations plan.
