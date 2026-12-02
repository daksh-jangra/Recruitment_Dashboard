# Recruitment Dashboard Frappe app

This source targets Frappe, ERPNext, and HRMS `version-15`. The Job Applicant
DocType fields used here were checked against the HRMS `version-15` source.
Changing release branches requires rechecking compatibility before migration.

## Local Bench commands

The local stack, site creation and app installation are scripted in
`local-frappe/` (see `local-frappe/README.md`). The app is baked into the
`sqf-frappe-app` image; after changing app code, rebuild that layer and
restart, then migrate:

```sh
cd local-frappe
docker compose --profile build build frappe-app && docker compose up -d --wait
docker compose exec backend bench --site hr.localhost migrate
```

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
