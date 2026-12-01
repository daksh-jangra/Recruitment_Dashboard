# Recruitment Dashboard Frappe app

This source targets Frappe, ERPNext, and HRMS `version-15`. The Job Applicant
DocType fields used here were checked against the HRMS `version-15` source.
Changing release branches requires rechecking compatibility before migration.

## Local Bench commands

These commands are run inside the local Bench container. `<bench-service>` is a
placeholder for the service name in the not-yet-created Compose file;
`/workspace/dashboard-app` is the intended container mount point, not a
developer-specific host path. Set `FRAPPE_SITE_NAME` from the local `.env`
using the environment-loading method established with the Compose setup.

```sh
docker compose exec <bench-service> bench new-site "$FRAPPE_SITE_NAME"
docker compose exec <bench-service> bench get-app --soft-link /workspace/dashboard-app
docker compose exec <bench-service> bench --site "$FRAPPE_SITE_NAME" install-app recruitment_dashboard
docker compose exec <bench-service> bench --site "$FRAPPE_SITE_NAME" migrate
```

`bench get-app` can link a local filesystem app into a Bench. `install-app`
installs it on the selected site; `migrate` syncs DocType definitions and
fixtures. The Compose service and environment wiring remain to be implemented
and verified in the appropriate step.

Frappe's documented scaffold command, if creating a new app rather than using
this checked-in app source, is:

```sh
bench new-app recruitment_dashboard
```

Do not run `bench new-app` over this existing source. Do not run these commands
against a production site until the production go/no-go checklist passes.
App publisher and license metadata remain unset until confirmed.

## Applicant form section order

1. Standard Job Applicant details: candidate name, email, mobile, and the
   existing `job_title` link to Job Opening.
2. Candidate Details: date of birth, father's/husband's name, address.
3. Qualifications: child table.
4. Experience: child table.
5. Declaration: declaration text, text version, accepted flag, typed name,
   signature image.
6. Submission Metadata: submission UUID, reference number, submitted time,
   submitted IP.
7. Remaining standard HRMS Job Applicant fields.

`submission_uuid` and `reference_number` are unique fields. The ingest step
must populate them and handle database uniqueness failures as idempotent
duplicates. Their uniqueness behavior must be checked on the actual version-15
site before any migration to a site containing existing Job Applicant records.

The signature is modeled as an `Attach Image` field only. Private file storage
and authenticated document access are not implemented here; those are the
documents checkpoint. Do not store real applicant data until that checkpoint
has been completed.

## Reproducibility and tests

The two child DocTypes are stored as app DocType JSON; Job Applicant additions
are stored as a `Custom Field` fixture. No data migration is needed for this
initial schema, so `patches.txt` is intentionally empty. Add a versioned patch
only when an actual data migration is required.

From the project root, run the schema contract tests with:

```sh
python3 -m unittest discover -s dashboard-app/tests -v
```
