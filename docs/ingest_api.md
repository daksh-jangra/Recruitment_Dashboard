# WordPress-to-Frappe ingest API (`sqf-outbox-v1`)

The WordPress plugin keeps each application in its private outbox
(`submission.json`, `meta.json` and `files/`). The dashboard accepts that
format as it is, so the plugin sends exactly what it stored.

## Request

```text
POST /api/method/recruitment_dashboard.api.ingest
Content-Type: multipart/form-data; boundary=…
X-Recruitment-Timestamp: <Unix seconds>
X-Recruitment-Signature: <lowercase hex HMAC-SHA256>
```

Multipart parts:

| Part | Content |
| --- | --- |
| `payload` (form field) | The exact bytes of the outbox `submission.json` (UTF-8 JSON, at most 512 KB). |
| One file part per `files[]` entry | Field name = the entry's `slot`; filename = its `stored_name`; content = the stored file. |

The payload has `"schema": "sqf-outbox-v1"` and exactly the keys the plugin
writes (unknown or missing keys are rejected). Each `files[]` entry gives
`slot`, `stored_name`, `original_name`, `mime`, `size`, `sha256` and `source`;
the dashboard checks that every file part matches its entry exactly, byte for
byte. `original_name` is never stored; it is `null` for a signature drawn on
the form (`source: "drawn"`) and a file name for every uploaded file.

| Slot | Count | Types |
| --- | --- | --- |
| `doc_cv` | exactly 1 | PDF |
| `doc_photo` | exactly 1 | JPEG, PNG |
| `signature` | exactly 1 | JPEG, PNG |
| `proof_class_x`, `proof_class_xii`, `proof_graduation`, `proof_post_graduation`, `proof_bed`, `proof_ctet` | 1 for each of these qualifications the applicant filled in | PDF, JPEG, PNG |
| `proof_additional_1` to `proof_additional_5` | 1 for each additional qualification | PDF, JPEG, PNG |
| `proof_experience_1` to `proof_experience_10` | 1 for each job | PDF, JPEG, PNG |

Each qualification and job row must come with exactly its own proof, and no
others (since form `form-spec-2026-12-03`). The older slots `doc_marksheet`,
`doc_degree`, `doc_bedctet` and `doc_experience` (0 to 2 each) are accepted
only from the earlier form `form-spec-2026-12-01`, so nothing already saved
is lost.

Limits: 5,000,000 bytes per file, 40,000,000 bytes for all files, 25 files.
The same limits are in the plugin; `dashboard-app/tests/test_plugin_contract.py`
fails if the two sides drift apart.

### Signature

```text
HMAC-SHA256(secret, ASCII(timestamp) + "." + raw_request_body)
```

The body is signed exactly as sent, including multipart boundaries.
Timestamps older than 300 seconds, or more than 60 seconds in the future, are
rejected. The future allowance is a local assumption to verify.

### File checks

Every file is inspected, not trusted:

- The real type is detected from the content (`python-magic`, which needs the
  system `libmagic`; if it is missing, the endpoint refuses with 503 rather than
  skipping the check).
- PDFs are opened with `pypdf`. Encrypted, damaged, or active-content PDFs
  (JavaScript, Launch actions, embedded media or XFA forms) are refused.
- Images are decoded with Pillow and limited to 40 million pixels.

## Responses

Success (HTTP 200):

```json
{"message": {"submission_uuid": "…", "reference": "SQF-…", "status": "created"}}
```

`status` is `duplicate` when the same submission was already received. The
application is not created twice. The Job Applicant record is named by the
`SQF-…` reference. The sender deletes its local copy only when **both** the UUID
and the reference in the reply match what it sent.

Errors give a short code (never applicant data) and an HTTP status:

| HTTP | Meaning | Plugin sender does |
| --- | --- | --- |
| 400 | Payload or file list is wrong | Marks it **failed** (needs a person) |
| 401 | Signature missing, wrong or expired | Retries later |
| 409 | Same UUID or reference, different content | Marks it **failed** |
| 413 | Too large | Marks it **failed** |
| 415 | File type or content refused | Marks it **failed** |
| 422 | Job Opening missing or closed | Marks it **failed** |
| 429 | Rate limit | Retries later |
| 503 | Dashboard not configured | Retries later |
| 500 | Unexpected error (`internal_error`); nothing is kept | Retries later |

Network errors and replies that do not match also lead to a retry. Retries
wait 1 minute, then 2, 4, 8 … up to 6 hours (±20% random spread), for up to
15 attempts (about 45 hours) before the application is marked failed. An
administrator can resend a failed application from **Tools → Application
delivery** in wp-admin.

## Dashboard configuration (environment)

| Variable | Default | Purpose |
| --- | --- | --- |
| `RECRUITMENT_INGEST_HMAC_SECRET` | Required | Shared secret, at least 32 bytes. |
| `RECRUITMENT_INGEST_USER` | Required | Service user that creates the records. |
| `RECRUITMENT_MAX_REQUEST_BYTES` | `47185920` | Largest request body (45 MiB). |
| `RECRUITMENT_INGEST_RATE_LIMIT` | `10` | Requests per applicant IP per window. |
| `RECRUITMENT_INGEST_RATE_WINDOW` | `60` | Window in seconds. |

The service user must be an enabled **Website User** that has only the
`Recruitment Ingest` role and no API key. The endpoint checks this on every
request and refuses with 503 otherwise. A permission hook lets this user create
File records only while an ingest is running; it can never read, change or list
them.

## WordPress configuration (wp-config.php, values from the environment)

| Constant | Purpose |
| --- | --- |
| `SQF_DASHBOARD_INGEST_URL` | Full URL of the endpoint above. Must be `https://`. |
| `SQF_INGEST_HMAC_SECRET` | The same shared secret. Never stored in the database. |
| `SQF_INGEST_ALLOW_HTTP` | Local Docker only: allows a plain `http://` URL. |

## Tests

From the project root:

```sh
python3 -m unittest discover -s dashboard-app/tests -v
```

```sh
python3 local-frappe/tests/test_ingest_e2e.py
```

```sh
sh wp-plugin/tests/run.sh
```

The first runs without a dashboard. The second needs the local Frappe stack
(`local-frappe/README.md`). The third needs the local WordPress stack
(`local-wp/README.md`). All three use only fake data.

## Curl examples (local stack only)

These send fake applications to the local dashboard at
`http://127.0.0.1:8090`. Load the local secret into the shell first. It comes
from the gitignored `local-frappe/.env`, so it does not end up in your shell
history:

```sh
set -a; . local-frappe/.env; set +a
```

```sh
INGEST_URL="http://hr.localhost:8090/api/method/recruitment_dashboard.api.ingest"
```

Build a fake body and sign it (the builder prints the `Content-Type` header to
use):

```sh
BODY_FILE="$(mktemp)"; CT="$(python3 ops/build_ingest_example.py --case valid --output "$BODY_FILE")"; TS="$(date +%s)"; SIG="$(python3 ops/sign_ingest_request.py "$TS" "$BODY_FILE")"
```

**Valid application** (expect 200, `"status": "created"`):

```sh
curl -sS -X POST "$INGEST_URL" -H "$CT" -H "X-Recruitment-Timestamp: $TS" -H "X-Recruitment-Signature: $SIG" --data-binary "@$BODY_FILE"
```

**Same request again** (expect 200, `"status": "duplicate"`, the same reference): run the same command again within five minutes.

**Bad signature** (expect 401):

```sh
curl -sS -X POST "$INGEST_URL" -H "$CT" -H "X-Recruitment-Timestamp: $TS" -H "X-Recruitment-Signature: $(printf '0%.0s' $(seq 64))" --data-binary "@$BODY_FILE"
```

**Oversized file** (expect 413) and **wrong file type** (expect 415): rebuild the
body with `--case oversized` or `--case wrong-mime`, sign it again, and send it
with the valid command.

Delete the body files afterwards (`rm "$BODY_FILE"`).
