# WordPress-to-Frappe ingest API

## Contract

The endpoint is:

```text
POST /api/method/recruitment_dashboard.api.ingest
Content-Type: multipart/form-data
```

The only form field is `payload`, containing JSON. The only file fields are
`signature` (exactly one PNG/JPEG) and optional repeated `documents` (PDF,
PNG, or JPEG). The payload uses the record shape in `dashboard-app/README.md`;
unknown keys are rejected. It accepts 1–50 qualification rows, 0–50 experience
rows, and up to 20 documents. The source Job Opening must already exist.

The request is signed over the exact bytes sent, including multipart boundaries:

```text
HMAC-SHA256(secret, ASCII(timestamp) + "." + raw_request_body)
```

Send the Unix timestamp in `X-Recruitment-Timestamp` and the lowercase hex
digest in `X-Recruitment-Signature`. Timestamps older than five minutes or more
than 60 seconds in the future are rejected. The future-skew allowance is a
local assumption to verify. Reusing the same signed submission UUID returns
the existing application ID and reference number.

Configuration comes from the environment:

| Variable | Default | Purpose |
| --- | --- | --- |
| `RECRUITMENT_INGEST_HMAC_SECRET` | Required | Shared HMAC secret, at least 32 bytes. |
| `RECRUITMENT_INGEST_USER` | Required | Enabled Frappe service user, not `Administrator` or `Guest`. |
| `RECRUITMENT_MAX_UPLOAD_BYTES` | `5000000` | Maximum bytes per file (5 MB). |
| `RECRUITMENT_MAX_REQUEST_BYTES` | `26214400` | Maximum total multipart body bytes (25 MiB). |
| `RECRUITMENT_INGEST_RATE_LIMIT` | `10` | Requests per signed applicant IP within the window. |
| `RECRUITMENT_INGEST_RATE_WINDOW` | `60` | Rate-limit window in seconds. |

Frappe's request-size limit and the reverse proxy must also be configured to
allow no more than the chosen total-body limit. `python-magic` and the system
`libmagic` library are required; missing MIME detection fails closed.
The endpoint itself does not log applicant payloads or filenames. Review
Frappe, reverse-proxy, and error-snapshot logging in the local stack before
claiming the whole deployment meets the no-PII-in-logs requirement.

The configured service user must be an enabled `Website User` (the custom role
must not grant Desk access), have only the
`Recruitment Ingest` role, and have API access disabled. That role needs Job
Applicant create permission, owner-scoped write permission for new applicants
(to attach files), and File create permission. It must not have Job Applicant
global write, read, delete, submit, cancel, amend, import, report, export,
print, email, or share permission. The endpoint checks these conditions. A Frappe `has_permission` hook additionally blocks
this user from reading, changing, or deleting any File record, and a
`permission_query_conditions` hook hides File rows from list queries. Uploads
use Frappe's `save_file` internally after the Job Applicant write check. Do
not give the account interactive credentials or generate Frappe API keys/secrets.

## Tests

From the project root:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s dashboard-app/tests -v
```

These are pure security/validation tests with fake data. They do not need a
Frappe site. The API itself still needs an end-to-end test in the local Compose
stack after that stack and its least-privilege user are configured.
TODO(verify): On a local Frappe v15 site, verify the Role Permission Manager
setup, the File permission hook, and direct private-file download denial for
the ingest user before treating the endpoint as deployment-ready.

## Curl examples

Set `INGEST_URL` to the local API address. The fake request uses a placeholder
Job Opening; replace it with an existing fake Job Opening in the test site.
`RECRUITMENT_INGEST_HMAC_SECRET`
must be exported in the shell for the signing helper. Never put a real secret
in the command history.

Build an exact body and sign the bytes that curl will send:

```sh
BODY_FILE="$(mktemp)"
python3 ops/build_ingest_example.py \
  --case valid \
  --job-opening "$FAKE_JOB_OPENING" \
  --output "$BODY_FILE"
TIMESTAMP="$(date +%s)"
SIGNATURE="$(python3 ops/sign_ingest_request.py "$TIMESTAMP" "$BODY_FILE")"
```

**Valid submission:**

```sh
curl --request POST "$INGEST_URL" \
  --header "Content-Type: multipart/form-data; boundary=----RecruitmentDashboardBoundary7MA4YWxk" \
  --header "X-Recruitment-Timestamp: $TIMESTAMP" \
  --header "X-Recruitment-Signature: $SIGNATURE" \
  --data-binary "@$BODY_FILE"
```

**Bad signature:** reuse the valid body but send a deliberately invalid digest.

```sh
curl --request POST "$INGEST_URL" \
  --header "Content-Type: multipart/form-data; boundary=----RecruitmentDashboardBoundary7MA4YWxk" \
  --header "X-Recruitment-Timestamp: $TIMESTAMP" \
  --header "X-Recruitment-Signature: 0000000000000000000000000000000000000000000000000000000000000000" \
  --data-binary "@$BODY_FILE"
```

**Stale replay:** sign the same body with a timestamp older than five minutes.

```sh
STALE_TIMESTAMP="$(( $(date +%s) - 301 ))"
STALE_SIGNATURE="$(python3 ops/sign_ingest_request.py "$STALE_TIMESTAMP" "$BODY_FILE")"
curl --request POST "$INGEST_URL" \
  --header "Content-Type: multipart/form-data; boundary=----RecruitmentDashboardBoundary7MA4YWxk" \
  --header "X-Recruitment-Timestamp: $STALE_TIMESTAMP" \
  --header "X-Recruitment-Signature: $STALE_SIGNATURE" \
  --data-binary "@$BODY_FILE"
```

**Duplicate:** send the exact valid request a second time within five minutes;
the same application ID and reference number should be returned.

```sh
curl --request POST "$INGEST_URL" \
  --header "Content-Type: multipart/form-data; boundary=----RecruitmentDashboardBoundary7MA4YWxk" \
  --header "X-Recruitment-Timestamp: $TIMESTAMP" \
  --header "X-Recruitment-Signature: $SIGNATURE" \
  --data-binary "@$BODY_FILE"
```

**Oversized file:** the builder includes a fake PDF larger than 5 MB.

```sh
BODY_FILE="$(mktemp)"
python3 ops/build_ingest_example.py \
  --case oversized \
  --job-opening "$FAKE_JOB_OPENING" \
  --output "$BODY_FILE"
TIMESTAMP="$(date +%s)"
SIGNATURE="$(python3 ops/sign_ingest_request.py "$TIMESTAMP" "$BODY_FILE")"
curl --request POST "$INGEST_URL" \
  --header "Content-Type: multipart/form-data; boundary=----RecruitmentDashboardBoundary7MA4YWxk" \
  --header "X-Recruitment-Timestamp: $TIMESTAMP" \
  --header "X-Recruitment-Signature: $SIGNATURE" \
  --data-binary "@$BODY_FILE"
```

**Wrong MIME:** the builder labels fake HTML as PDF; the server must reject its
detected MIME type.

```sh
BODY_FILE="$(mktemp)"
python3 ops/build_ingest_example.py \
  --case wrong-mime \
  --job-opening "$FAKE_JOB_OPENING" \
  --output "$BODY_FILE"
TIMESTAMP="$(date +%s)"
SIGNATURE="$(python3 ops/sign_ingest_request.py "$TIMESTAMP" "$BODY_FILE")"
curl --request POST "$INGEST_URL" \
  --header "Content-Type: multipart/form-data; boundary=----RecruitmentDashboardBoundary7MA4YWxk" \
  --header "X-Recruitment-Timestamp: $TIMESTAMP" \
  --header "X-Recruitment-Signature: $SIGNATURE" \
  --data-binary "@$BODY_FILE"
```

Remove temporary body files after testing. All examples use synthetic data.
