# HR application-review system: go/no-go checklist

Use this checklist before accepting real applicant data. A failed production
gate means **NO-GO** until corrected. Do not use real applicant information in
installation, connectivity, or acceptance tests.

## Current decision

**NO-GO for production deployment.** The server OS/RAM, dashboard domain,
WordPress form plugin, Frappe release, and backup destination are not confirmed.
Frappe HRMS is not installed yet. The local project workstation's OS is not a
substitute for the dashboard server's OS.

## Deployment gates

| Check | Pass condition | Failure action |
| --- | --- | --- |
| Target server | OS/release and RAM are collected on the actual dashboard server; chosen Frappe release supports that OS and meets verified capacity needs. | Stop installation. Switch to FastAPI only if Frappe cannot be supported on the available host and a separately sized/operable FastAPI deployment is feasible. |
| Release compatibility | Frappe, ERPNext, and HRMS use mutually compatible, pinned release branches; requirements are checked against official release documentation. | No-go. Do not install an unpinned or development branch. A verified incompatibility that blocks HRMS on supported Frappe releases is a FastAPI decision gate. |
| Domain, DNS, and TLS | A controlled domain resolves to the dashboard server; HTTPS is valid; certificate renewal is scheduled and verified. | No-go until corrected. This alone does not require FastAPI. |
| WordPress plugin | The actual plugin and its supported extension/hook mechanism are identified; the connector can be implemented and tested without relying on guessed plugin APIs. | No-go until verified. If the required server-to-server submission cannot be safely supported by the installed plugin, compare a plugin change with a FastAPI endpoint; do not assume the plugin dictates the backend. |
| WordPress egress | `DASHBOARD_DOMAIN=<hostname> php ops/wp_connectivity_test.php` establishes verified HTTPS connectivity from the WordPress host to the fixed dashboard hostname. | Fix DNS, TLS, firewall, or host egress first. This is not a reason by itself to switch backend frameworks. |
| Real cron | The temporary challenge from `ops/wp_connectivity_test.php` executes through the host's real scheduler and reports PASS. Remove the temporary cron line afterward. | If cron is unavailable, document it and redesign only features that require scheduled work. Application submissions are request-driven; cron failure alone does not require FastAPI. |
| Firewall | Provider and host firewalls expose only SSH (restricted where possible), HTTP 80, and HTTPS 443. MariaDB, Redis, and internal app ports are not public. | No-go until corrected. |
| Backups | A private off-server destination is selected; backups are encrypted and access-restricted, retained for 30 days, and a restore has been rehearsed. | No-go until corrected. The destination is currently unknown. This does not by itself require FastAPI. |
| WordPress PHP upload limits | On the live host's web PHP (Apache module, not CLI): `post_max_size` ≥ 25M, `upload_max_filesize` ≥ 5M, `max_file_uploads` ≥ 11. On 2026-12-01 `post_max_size` was 12M. The server administrator makes this change; this project does not change the live server. | No-go for the application form until corrected; full 20 MB applications would be discarded. |

## Application and security gates

- [ ] Aadhaar is omitted entirely from forms, storage, logs, documents, exports,
  and test fixtures.
- [ ] Per-file upload limit is 5 MB and is enforced server-side. File type and
  content validation, size limits, private storage, and authorized download
  access are tested.
- [ ] Only HR Admin and HR Manager can view sensitive applicant fields.
- [ ] HMAC signatures are verified server-side with secrets supplied through
  the verified secret-management mechanism, never source code or applicant
  database fields. Invalid signatures fail closed.
- [ ] Idempotency keys prevent duplicate application creation on retries.
- [ ] Request fields and status transitions are allowlisted and validated
  server-side.
- [ ] Applicant PII is absent from application, web-server, worker, and
  integration logs, and from email notifications.
- [ ] Rejected applications follow the 12-month retention policy, with deletion
  behavior tested and recorded.
- [ ] Fake data only is used in tests and acceptance testing.

`TODO(verify):` Confirm Frappe/HRMS behavior for private document access,
role-level field permissions, secret handling, audit/logging controls, status
customization, and data deletion for the selected release. These are release-
and configuration-dependent; do not infer them from this checklist.

## When to switch to a custom FastAPI build

Switch to evaluating FastAPI (not directly to production) if one or more of
these **backend fit** failures is confirmed:

1. No supported Frappe/ERPNext/HRMS release can be installed and maintained on
   the available server/OS, and changing the host or using the recommended
   container deployment is not acceptable.
2. A tested Frappe HRMS prototype cannot implement the required application
   record, review statuses, private documents, role restrictions, and retention
   safely without unsupported or unmaintainable modifications.
3. The required WordPress-to-dashboard integration cannot be implemented with
   verified plugin behavior and safe request handling in the Frappe deployment,
   while a separately supportable FastAPI endpoint can meet the same controls.

Do **not** switch frameworks solely because the WordPress host blocks outbound
HTTPS, a cron scheduler is unavailable, backups are not configured, DNS/TLS is
broken, or server sizing is unknown. Those are infrastructure gates that must
be resolved for either backend. FastAPI is also a no-go unless an owner can
operate its patching, monitoring, backups, access control, and incident
response.

## Running the security checks

Requires PHP CLI. From the project root, run:

```sh
php -l ops/wp_connectivity_test.php
php -l ops/test_wp_connectivity_test.php
php ops/test_wp_connectivity_test.php
```

The tests use fake hostnames and local loopback only; they do not contact the
dashboard or include applicant data. To run the actual WordPress-host
connectivity check, set `DASHBOARD_DOMAIN` to the confirmed hostname and follow
the temporary real-cron challenge instructions printed by the script.
